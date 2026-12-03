"""루멘콘덴서 가치망(국면 → 이길 확률) 학습.

국면 데이터는 ``manage.py audit_simulator_ai --positions <파일>.jsonl.gz``로 모은다
(``LumenGG/battlelog/game/ai_positions.py``). 이 스크립트는 Django 없이 PyTorch만으로 돈다.

    # 학습용 가상환경(.venv-train)에서
    python scripts/value_net/train.py .temp/value-net/positions.jsonl.gz --out .temp/value-net/model

결과: ``model/model.pt``(가중치), ``model/vocab.json``(특징 사전), 검증 손실·정확도.
비교 기준으로 "체력 차이만 보는 예측"의 정확도도 함께 출력한다.
"""

import argparse
import gzip
import json
import math
import random
from collections import Counter
from pathlib import Path

import numpy as np
import torch
from torch import nn

# 카드 구역별 다중 원-핫(코드별 장수). me = 이 국면의 좌석, rival = 상대.
ZONES = [
    ('me', 'hand'), ('me', 'list'), ('me', 'lumen'), ('me', 'break'), ('me', 'ultimate'),
    ('rival', 'hand_known'), ('rival', 'list'), ('rival', 'lumen'), ('rival', 'break'), ('rival', 'recent'),
]
SCALARS = [
    'me_hp', 'rival_hp', 'hp_diff', 'me_fp', 'rival_fp', 'fp_diff', 'turn',
    'me_hand', 'rival_hand', 'me_list', 'rival_list', 'me_lumen', 'rival_lumen', 'me_side', 'rival_side',
    'me_is_p1',
]


def read_positions(paths):
    rows = []
    for path in paths:
        with gzip.open(path, 'rt', encoding='utf-8') as handle:
            rows += [json.loads(line) for line in handle if line.strip()]
    return rows


def build_vocab(rows, min_count=1):
    cards, chars, counters = Counter(), Counter(), Counter()
    for row in rows:
        for who, zone in ZONES:
            cards.update(row[who].get(zone) or [])
        for who in ('me', 'rival'):
            chars[row[who].get('char') or '?'] += 1
            counters.update((row[who].get('counters') or {}).keys())
    return {
        'cards': sorted(code for code, count in cards.items() if count >= min_count),
        'chars': sorted(chars),
        'counters': sorted(counters),
    }


def feature_size(vocab):
    return (
        len(ZONES) * len(vocab['cards']) + 2 * len(vocab['chars'])
        + 2 * len(vocab['counters']) + len(SCALARS)
    )


def featurize(row, vocab, index=None):
    """국면 한 개 → 1차원 특징 벡터(float32)."""
    index = index or {
        'cards': {code: i for i, code in enumerate(vocab['cards'])},
        'chars': {name: i for i, name in enumerate(vocab['chars'])},
        'counters': {name: i for i, name in enumerate(vocab['counters'])},
    }
    n_cards = len(vocab['cards'])
    vector = np.zeros(feature_size(vocab), dtype=np.float32)
    offset = 0
    for who, zone in ZONES:
        for code in row[who].get(zone) or []:
            position = index['cards'].get(code)
            if position is not None:
                vector[offset + position] += 1.0
        offset += n_cards
    for who in ('me', 'rival'):
        position = index['chars'].get(row[who].get('char') or '?')
        if position is not None:
            vector[offset + position] = 1.0
        offset += len(vocab['chars'])
    for who in ('me', 'rival'):
        for name, value in (row[who].get('counters') or {}).items():
            position = index['counters'].get(name)
            if position is not None:
                vector[offset + position] = float(value) / 5.0
        offset += len(vocab['counters'])
    me, rival = row['me'], row['rival']

    def hp(player):
        return float(player.get('hp') or 0) / float(player.get('initial_hp') or 5000)

    scalars = [
        hp(me), hp(rival), hp(me) - hp(rival),
        float(me.get('fp') or 0) / 10, float(rival.get('fp') or 0) / 10,
        (float(me.get('fp') or 0) - float(rival.get('fp') or 0)) / 10,
        float(row.get('turn') or 0) / 20,
        len(me.get('hand') or []) / 8, float(rival.get('hand_size') or 0) / 8,
        len(me.get('list') or []) / 8, len(rival.get('list') or []) / 8,
        float(me.get('lumen_size') or 0) / 8, float(rival.get('lumen_size') or 0) / 8,
        float(me.get('side_size') or 0) / 5, float(rival.get('side_size') or 0) / 5,
        # 좌석: 자가 대전에서 p2가 61%를 이겼다(선후 차이).
        1.0 if row.get('side') == 'p1' else 0.0,
    ]
    vector[offset:offset + len(scalars)] = scalars
    return vector


class ValueNet(nn.Module):
    def __init__(self, inputs, hidden=256, dropout=0.2):
        super().__init__()
        self.layers = nn.Sequential(
            nn.Dropout(dropout / 2),
            nn.Linear(inputs, hidden), nn.ReLU(), nn.Dropout(dropout),
            nn.Linear(hidden, hidden // 2), nn.ReLU(),
            nn.Linear(hidden // 2, 1),
        )

    def forward(self, x):
        return self.layers(x).squeeze(-1)


def split_by_game(rows, holdout, seed):
    """같은 판의 국면이 학습·검증에 나뉘면 답을 외우므로 판 단위로 나눈다."""
    games = sorted({(row.get('pair'), row.get('game'), row.get('source', '')) for row in rows})
    random.Random(seed).shuffle(games)
    held = set(games[:max(1, int(len(games) * holdout))])
    train = [row for row in rows if (row.get('pair'), row.get('game'), row.get('source', '')) not in held]
    valid = [row for row in rows if (row.get('pair'), row.get('game'), row.get('source', '')) in held]
    return train, valid


def accuracy(probabilities, labels):
    decisive = labels != 0.5
    if not decisive.any():
        return float('nan')
    return float(((probabilities[decisive] > 0.5) == (labels[decisive] > 0.5)).mean())


def export_json(model, vocab, rows, path, checks=20):
    """서버 추론(``battlelog/game/ai_value.py``)용 JSON. 확인용 국면과 PyTorch가 계산한 확률을 함께 넣는다."""
    model = model.cpu().eval()
    layers = [
        {'weight': layer.weight.detach().tolist(), 'bias': layer.bias.detach().tolist()}
        for layer in model.layers if isinstance(layer, nn.Linear)
    ]
    samples = rows[:checks]
    with torch.no_grad():
        x = torch.from_numpy(np.stack([featurize(row, vocab) for row in samples]))
        probabilities = torch.sigmoid(model(x)).tolist()
    payload = {
        'format': 1,
        'vocab': {key: vocab[key] for key in ('cards', 'chars', 'counters')},
        'layers': layers,
        'checks': [
            {'position': {key: row[key] for key in ('turn', 'side', 'me', 'rival')}, 'probability': p}
            for row, p in zip(samples, probabilities)
        ],
    }
    Path(path).write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('positions', nargs='+', help='국면 파일(.jsonl.gz), 여러 개 가능(기계별 파일)')
    parser.add_argument('--out', default='.temp/value-net/model')
    parser.add_argument('--epochs', type=int, default=30)
    parser.add_argument('--batch', type=int, default=256)
    parser.add_argument('--lr', type=float, default=3e-4)
    parser.add_argument('--holdout', type=float, default=0.15, help='검증으로 뺄 판 비율')
    parser.add_argument('--seed', type=int, default=0)
    parser.add_argument('--hidden', type=int, default=64, help='은닉층 크기(데이터가 적으면 작게)')
    parser.add_argument('--dropout', type=float, default=0.5)
    parser.add_argument('--weight-decay', type=float, default=1e-3)
    parser.add_argument(
        '--export-only', action='store_true',
        help='학습하지 않고 --out의 model.pt·vocab.json을 서버용 value_net.json으로만 내보낸다',
    )
    parser.add_argument('--patience', type=int, default=5, help='검증 손실이 이만큼 회차 동안 나아지지 않으면 멈춘다')
    args = parser.parse_args()

    torch.manual_seed(args.seed)
    device = 'cuda' if torch.cuda.is_available() else 'cpu'
    print(f'장치: {device}' + (f' ({torch.cuda.get_device_name(0)})' if device == 'cuda' else ''))

    rows = read_positions(args.positions)
    out = Path(args.out)
    if args.export_only:
        vocab = json.loads((out / 'vocab.json').read_text(encoding='utf-8'))
        model = ValueNet(feature_size(vocab), vocab.get('hidden', args.hidden), vocab.get('dropout', args.dropout))
        model.load_state_dict(torch.load(out / 'model.pt', map_location='cpu'))
        export_json(model, vocab, rows, out / 'value_net.json')
        print(f'내보냄: {out / "value_net.json"}')
        return
    train_rows, valid_rows = split_by_game(rows, args.holdout, args.seed)
    vocab = build_vocab(train_rows)
    print(f'국면 {len(rows)}개 (학습 {len(train_rows)}, 검증 {len(valid_rows)}), 특징 {feature_size(vocab)}개')

    def tensors(items):
        x = np.stack([featurize(row, vocab) for row in items])
        y = np.array([row['result'] for row in items], dtype=np.float32)
        return torch.from_numpy(x), torch.from_numpy(y)

    x_train, y_train = tensors(train_rows)
    x_valid, y_valid = tensors(valid_rows)
    model = ValueNet(x_train.shape[1], args.hidden, args.dropout).to(device)
    optimizer = torch.optim.Adam(model.parameters(), lr=args.lr, weight_decay=args.weight_decay)
    loss_fn = nn.BCEWithLogitsLoss()

    # 비교 기준: 체력이 더 많은 쪽이 이긴다고 보는 예측
    hp_column = len(ZONES) * len(vocab['cards']) + 2 * len(vocab['chars']) + 2 * len(vocab['counters']) + 2
    baseline = accuracy((x_valid[:, hp_column] > 0).float().numpy() * 0.98 + 0.01, y_valid.numpy())
    print(f'비교 기준(체력 차이만): 검증 정확도 {baseline:.3f}')

    best = math.inf
    stale = 0
    out.mkdir(parents=True, exist_ok=True)
    for epoch in range(1, args.epochs + 1):
        model.train()
        order = torch.randperm(len(x_train))
        total = 0.0
        for start in range(0, len(order), args.batch):
            batch = order[start:start + args.batch]
            xb, yb = x_train[batch].to(device), y_train[batch].to(device)
            optimizer.zero_grad()
            loss = loss_fn(model(xb), yb)
            loss.backward()
            optimizer.step()
            total += loss.item() * len(batch)
        model.eval()
        with torch.no_grad():
            logits = model(x_valid.to(device))
            valid_loss = float(loss_fn(logits, y_valid.to(device)))
            valid_acc = accuracy(torch.sigmoid(logits).cpu().numpy(), y_valid.numpy())
        marker = ''
        if valid_loss < best:
            best = valid_loss
            torch.save(model.state_dict(), out / 'model.pt')
            marker = '  ← 저장'
            stale = 0
        else:
            stale += 1
        print(f'{epoch:3d}회차  학습 손실 {total / len(x_train):.4f}  검증 손실 {valid_loss:.4f}  검증 정확도 {valid_acc:.3f}{marker}')
        if stale >= args.patience:
            print(f'{args.patience}회차 동안 검증 손실이 나아지지 않아 멈춤(과적합 방지)')
            break
    (out / 'vocab.json').write_text(json.dumps(
        {**vocab, 'hidden': args.hidden, 'dropout': args.dropout}, ensure_ascii=False,
    ), encoding='utf-8')
    model.load_state_dict(torch.load(out / 'model.pt', map_location=device))
    export_json(model, vocab, valid_rows, out / 'value_net.json')
    print(f'완료: 가장 낮은 검증 손실 {best:.4f}, 저장 위치 {out} (서버용 value_net.json 포함)')


if __name__ == '__main__':
    main()
