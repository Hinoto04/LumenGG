from django.shortcuts import render, redirect
from django.urls import reverse
from django.core import serializers
from django.core.paginator import Paginator
from django.http import HttpResponse, Http404, JsonResponse
from django.db.models import Q, Count

from .models import QNA, QNARelation
from .forms import QnaSearchForm, QnaForm
from card.models import Card
from common.language import get_language
from common.rule_links import build_rule_lookup_index, related_rules_for_qna
from decorators import permission_required

import openpyxl, json

# Create your views here.
def index(req, template_name='qna/index.html'):
    page = req.GET.get('page', 1)
    
    form = QnaSearchForm(req.GET)
    if not form.is_valid():
        query = None
        faq = None
    else:
        query = form.cleaned_data['query']
        faq = form.cleaned_data['faq']

    if query:
        q = Q(title__contains=query) | Q(tags__contains=query)
        qna = QNA.objects.filter(q).order_by('-faq', '-created_at')
    else:
        qna = QNA.objects.all().order_by('-created_at')
    
    if faq:
        qna = qna.filter(faq=True)
    
    paginator = Paginator(qna, 30)
    page_data = paginator.get_page(page)
    language = get_language(req)
    rule_index = build_rule_lookup_index(language)
    for item in page_data.object_list:
        matched = related_rules_for_qna(item, language=language, limit=1, index=rule_index)
        item.primary_rule = matched[0] if matched else None

    context = {
        'form': form,
        'data': page_data
    }
    
    if req.user.is_authenticated:
        from common.activity import record_rule_read

        record_rule_read(req.user, 'qna')
    return render(req, template_name, context=context)

def indexV2(req):
    return index(req, 'qna/index_v2.html')

def detail(req, id=0, template_name='qna/detail.html'):
    try:
        qna = QNA.objects.get(id=id)
    except QNA.DoesNotExist:
        raise Http404('QNA가 존재하지 않습니다.')
    
    language = get_language(req)
    related_rules = related_rules_for_qna(qna, language=language, limit=4)
    lab_tab = next((rule['lab_tab'] for rule in related_rules if rule.get('lab_tab')), '')

    context = {
        'qna': qna,
        'related_rules': related_rules,
        'rule_lab_tab': lab_tab,
    }
    
    if req.user.is_authenticated:
        from common.activity import record_rule_read

        record_rule_read(req.user, 'qna')
    return render(req, template_name, context=context)

def detailV2(req, id=0):
    return detail(req, id, 'qna/detail_v2.html')

def qnaPreprocess(string: str):
    text = string.lstrip("Q").lstrip('A').\
        lstrip('1').lstrip('2').lstrip('3').lstrip('4').lstrip('5')\
            .lstrip('6').lstrip('7').lstrip('8').lstrip('9').lstrip('0')\
                .lstrip('.').lstrip(' ')
    text = text.replace('\\n', '').replace('.', '.\n')\
        .replace('??', '?').replace('?', '?\n')\
        .replace('!!', '!').replace('!', '!\n')\
        .replace('\n ', '\n').strip()
    ex = ['라이', '레피', '파이어', '바운스', '촙', '봄버', '드릴', '러시', '스위치', '울트라', '스크류', '캐치', '아아앗', '캐논']
    for e in ex:
        text = text.replace(e+'!\n', e+'! ')
    return text

@permission_required('qna.manage')
def create(req, template_name='qna/create.html', detail_route='qna:detail'):
    if req.method == 'GET':
        form = QnaForm()
        
        print(form.fields['question'].widget)
        return render(req, template_name, {'form': form})
    else:
        data = json.loads(req.body)
        errorContent = {'status': 200}
        try:
            newQNA = QNA(
                title = data['title'],
                question = data['question'],
                answer = data['answer'],
                tags = data['tags'],
                faq = ('faq' in data.keys())
            )
            newQNA.save()
        except:
            errorContent['msg'] =  '올바르지 않은 데이터가 있습니다.'
            return JsonResponse(errorContent)
        else:
            for cards in data['related']:
                rc = QNARelation(
                    qna = newQNA,
                    card_id = cards[0]
                )
                rc.save()
            
            content = {
                'status': 100,
                'url': reverse(detail_route, kwargs={'id': newQNA.id})
            }
            return JsonResponse(content)

def createV2(req):
    return create(req, 'qna/create_v2.html', 'qna:detail')

def createSearch(req):
    keyword = req.GET.get('keyword', '')
    
    if keyword != '':
        q = Q()
        q.add(Q(name__contains=keyword), q.OR)
        q.add(Q(keyword__contains=keyword), q.OR)
        cards = Card.objects.filter(q)
        
        sdata = serializers.serialize('json', cards)
        return JsonResponse(sdata, safe=False)
    else:
        return JsonResponse([], safe=False)

@permission_required('qna.manage')
def update(req, id=0, template_name='qna/update.html', detail_route='qna:detail'):
    try:
        qna = QNA.objects.get(id=id)
    except QNA.DoesNotExist:
        raise Http404('QNA가 존재하지 않습니다.')
    
    if req.method == 'GET':
        form = QnaForm(instance=qna)
        related = QNARelation.objects.filter(qna=qna)
        return render(req, template_name, {'form': form, 'related': related, 'qna': qna})
    else:
        data = json.loads(req.body)
        errorContent = {'status': 200}
        try:
            values = {
                'title': data['title'],
                'question': data['question'],
                'answer': data['answer'],
                'tags': data['tags'],
                'faq': 'faq' in data,
            }
            changed_fields = []
            for field, value in values.items():
                if getattr(qna, field) != value:
                    setattr(qna, field, value)
                    changed_fields.append(field)
            if changed_fields:
                qna.save(update_fields=[*changed_fields, 'created_at'])
        except:
            errorContent['msg'] =  '올바르지 않은 데이터가 있습니다.'
            return JsonResponse(errorContent)
        else:
            QNARelation.objects.filter(qna=qna).delete()
            for cards in data['related']:
                rc = QNARelation(
                    qna = qna,
                    card_id = cards[0]
                )
                rc.save()
            
            content = {
                'status': 100,
                'url': reverse(detail_route, kwargs={'id': qna.id})
            }
            return JsonResponse(content)

def updateV2(req, id=0):
    return update(req, id, 'qna/update_v2.html', 'qna:detail')

@permission_required('qna.manage')
def delete(req, id=0):
    try:
        qna = QNA.objects.get(id=id)
    except QNA.DoesNotExist:
        raise Http404('QNA가 존재하지 않습니다.')
    
    qna.delete()
    
    return redirect('qna:index')
    
def xlsxImport(req):
    wb = openpyxl.load_workbook('../QNA NEW.xlsx')
    sheet = wb.active
    
    for row in sheet.rows:
        newQNA = QNA(
            title = row[0].value,
            question = qnaPreprocess(row[1].value),
            answer = qnaPreprocess(row[2].value),
            faq = False,
        )
        #print("질문: ", newQNA.question)
        #print("답변: ", newQNA.answer)
        newQNA.save()
        if row[3].value == '없음':
            continue
        
        ps = ['팔괘엔진', '장막을 두른 칼날', '어쌔신', '가디언', '팔라딘']
        
        for c in row[3].value.split(', '):
            for p in ps:
                c = c.replace(p, '「'+p+'」')
            try:
                card = Card.objects.get(name=c)
            except Card.DoesNotExist:
                print(newQNA.question, " 카드 이름 오류 : ", c)
                continue
            newRelation = QNARelation(
                qna = newQNA,
                card = card
            )
            #print(newRelation)
            newRelation.save()
    
    return redirect('qna:index')

def special(req):
    page = req.GET.get('page', 1)
    
    form = QnaSearchForm(req.GET)
    if not form.is_valid():
        query = None
        faq = None
    else:
        query = form.cleaned_data['query']
        faq = form.cleaned_data['faq']

    if query:
        q = Q(title__contains=query) | Q(tags__contains=query)
        qna = QNA.objects.filter(q).order_by('-faq', '-created_at')
    else:
        qna = QNA.objects.all().order_by('-faq', '-created_at')
    
    if faq:
        qna = qna.filter(faq=True)
    
    qna = qna.annotate(num_related=Count('cards')).filter(num_related=0)
    
    paginator = Paginator(qna, 30)
    page_data = paginator.get_page(page)
    language = get_language(req)
    rule_index = build_rule_lookup_index(language)
    for item in page_data.object_list:
        matched = related_rules_for_qna(item, language=language, limit=1, index=rule_index)
        item.primary_rule = matched[0] if matched else None

    context = {
        'form': form,
        'data': page_data
    }
    
    return render(req, 'qna/index.html', context=context)
