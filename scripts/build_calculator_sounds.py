"""계산기 효과음(WAV)을 합성해 웹(static)과 앱(assets)에 같은 파일로 저장한다. 외부 음원은 쓰지 않는다."""
import math
import random
import struct
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGETS = [ROOT / 'LumenGG/static/v2/calculator-sounds', ROOT / 'mobile/assets/sounds']
RATE = 22050


def render(seconds, voice):
    return [voice(i / RATE) for i in range(int(seconds * RATE))]


def sweep(t, start, end, fall):
    """start에서 end로 떨어지는 음의 위상."""
    return 2 * math.pi * (end * t + (start - end) * fall * (1 - math.exp(-t / fall)))


def noise(seed):
    source = random.Random(seed)
    last = 0.0

    def sample(smooth):
        nonlocal last
        last += (source.uniform(-1, 1) - last) * smooth
        return last
    return sample


def hit(seconds, start, end, body, crack, seed):
    grit = noise(seed)
    return render(seconds, lambda t: body * math.sin(sweep(t, start, end, .035)) * math.exp(-t / (seconds * .28))
                  + crack * grit(.55) * math.exp(-t / .028))


def bells(seconds, notes, gap, level=.32, decay=.16):
    def voice(t):
        value = 0
        for index, note in enumerate(notes):
            local = t - index * gap
            if local >= 0:
                attack = min(1, local / .006)
                value += attack * math.exp(-local / decay) * (math.sin(2 * math.pi * note * local) + .25 * math.sin(4 * math.pi * note * local))
        return value * level
    return render(seconds, voice)


def down():
    grit = noise(9)
    return render(.75, lambda t: .75 * math.sin(sweep(t, 320, 42, .16)) * math.exp(-t / .26) + .4 * grit(.3) * math.exp(-t / .09))


SOUNDS = {
    'tap': render(.045, lambda t: .3 * math.sin(2 * math.pi * 1150 * t) * math.exp(-t / .009)),
    'hit1': hit(.16, 300, 130, .5, .3, 1),
    'hit2': hit(.26, 260, 85, .72, .5, 2),
    'hit3': hit(.42, 230, 52, .9, .8, 3),
    'heal': bells(.42, [659.3, 880, 1318.5], .07),
    'shield': bells(.3, [523.3, 1046.5], .035, .3, .1),
    'down': down(),
}


def main():
    for folder in TARGETS:
        folder.mkdir(parents=True, exist_ok=True)
        for name, samples in SOUNDS.items():
            tail = min(len(samples), 220)
            samples = [s * min(1, (len(samples) - i) / tail) for i, s in enumerate(samples)]
            data = b''.join(struct.pack('<h', int(max(-1, min(1, s)) * 30000)) for s in samples)
            with wave.open(str(folder / f'{name}.wav'), 'wb') as output:
                output.setparams((1, 2, RATE, len(samples), 'NONE', 'not compressed'))
                output.writeframes(data)


if __name__ == '__main__':
    main()
