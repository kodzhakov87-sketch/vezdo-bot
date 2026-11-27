"""Service matching landing page and validated requests, using the existing durable outbox."""
from __future__ import annotations
import html
import json
import re
from pathlib import Path

CATEGORIES = {
    'home': ('Дом и ремонт', 'Home & repairs', 'Сантехник, электрик, сборка мебели, ремонт квартиры или дома.', 'Plumbing, electrics, furniture assembly and home renovations.'),
    'climate': ('Кондиционеры и техника', 'Air conditioning & appliances', 'Чистка, установка и обслуживание кондиционеров. Ремонт бытовой техники.', 'AC cleaning, installation and servicing. Household appliance repairs.'),
    'cleaning': ('Уборка и химчистка', 'Cleaning & dry cleaning', 'Регулярная и генеральная уборка, уборка после ремонта, химчистка мебели.', 'Regular, deep and post-renovation cleaning. Upholstery cleaning.'),
    'documents': ('ВНЖ, визы и документы', 'Residence, visas & documents', 'Подбор специалиста по ВНЖ, переводам и подготовке документов для визовой подачи в Сербии, Боснии и Герцеговине или России.', 'Find help with residence permits, translations and documents for visa applications in Serbia, Bosnia and Herzegovina or Russia.'),
    'rental': ('Аренда жилья', 'Home rentals', 'Квартира или дом посуточно, помесячно или на год. Уточним район, даты и бюджет.', 'Apartments and houses for days, months or a year. Tell us your dates, area and budget.'),
    'auto': ('Автосервис', 'Car services', 'Диагностика, ремонт, шиномонтаж и уход за автомобилем.', 'Diagnostics, repairs, tyres and car care.'),
    'car-sale': ('Помощь с продажей авто', 'Help selling your car', 'Подготовка и размещение объявления, общение с покупателями и организация показов.', 'Prepare and publish a listing, handle buyer enquiries and arrange viewings.'),
    'moving': ('Переезды и доставка', 'Moving & delivery', 'Перевозка вещей, мебели и техники, грузчики, помощь с переездом.', 'Furniture and appliance transport, movers and relocation help.'),
    'property-care': ('Присмотр за жильём', 'Property care', 'Подготовка квартиры к приезду, передача ключей, уборка между гостями и мелкие работы.', 'Prepare a home for arrival, hand over keys, arrange guest changeovers and small repairs.'),
    'business': ('Помощь бизнесу', 'Business support', 'Подбор бухгалтера, переводчика и других специалистов под задачу компании.', 'Find an accountant, translator or another specialist for your business.'),
    'staff': ('Поиск сотрудников', 'Find employees', 'Постоянные и сезонные сотрудники для компании: обязанности, график и условия обсудим с вами.', 'Permanent and seasonal staff: we will clarify responsibilities, schedules and employment terms.'),
    'other': ('Другая задача', 'Something else', 'Не нашли нужное? Опишите ситуацию — менеджер уточнит, сможем ли мы помочь.', 'Can’t find your category? Describe the task and we will check how we can help.'),
}


def validate_service_request(value: dict) -> dict:
    if not isinstance(value, dict) or value.get('website'):
        raise ValueError('Invalid request')
    language=value.get('language','ru')
    category=value.get('category')
    role=value.get('role','client')
    if language not in {'ru','en'} or category not in CATEGORIES or role not in {'client','partner'} or value.get('consent') is not True:
        raise ValueError('Invalid selection or consent')
    payment=value.get('payment','discuss')
    if payment not in {'discuss','cash','invoice'}:raise ValueError('Invalid payment')
    fields={}
    for key,maximum,required in [('name',100,True),('contact',180,True),('city',100,True),('message',2400,True),('timing',160,False),('budget',100,False),('details',700,False)]:
        text=value.get(key,'')
        if not isinstance(text,str) or len(text)>maximum or '\x00' in text:
            raise ValueError('Invalid '+key)
        fields[key]=text.strip()
        if required and not fields[key]:raise ValueError('Missing '+key)
    fields['payment']={'discuss':'Обсудить с менеджером','cash':'Наличными','invoice':'По счёту / банковским переводом'}[payment]
    contact=fields['contact']
    if not (re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',contact) or re.fullmatch(r'@[A-Za-z0-9_]{5,32}',contact) or (re.fullmatch(r'\+?[\d ()-]{6,40}',contact) and len(re.sub(r'\D','',contact))>=6)):
        raise ValueError('Invalid contact')
    if len(fields['message'])<10:raise ValueError('Describe the request')
    source={}
    attribution=value.get('attribution',{})
    if not isinstance(attribution,dict):raise ValueError('Invalid source')
    for key in ('utm_source','utm_medium','utm_campaign','utm_content'):
        text=attribution.get(key,'')
        if not isinstance(text,str) or len(text)>150:raise ValueError('Invalid source')
        if text:source[key]=text
    return {'kind':'service','service':'custom','platform':'services','language':language,'category':category,'role':role,'answers':fields,'consent':True,'attribution':source}


def notification_messages(identifier: str, value: dict) -> list[str]:
    lines=['<b>VEZDOM · '+('Партнёрство' if value['role']=='partner' else CATEGORIES[value['category']][0])+'</b>', 'Заявка <code>'+html.escape(identifier)+'</code>', 'Язык: '+value['language'].upper()]
    labels={'name':'Имя','contact':'Контакт','city':'Город','message':'Задача','timing':'Когда нужно','budget':'Бюджет','details':'Уточнения','payment':'Предпочтительная оплата'}
    for key,text in value['answers'].items():
        if text:lines.append('<b>'+labels[key]+':</b> '+html.escape(text))
    lines.append('Согласие на связь: да. Передачу контактов исполнителю согласовать с клиентом.')
    # Split by escaped text length so a long description is delivered in full.
    chunks=[];current=''
    for line in lines:
        if len(current)+len(line)+1>3500:
            chunks.append(current);current=''
        if len(line)>3500:
            # Escape can expand individual characters; keep tags outside oversized plain text.
            plain=html.unescape(re.sub('<[^>]+>','',line))
            for start in range(0,len(plain),450):chunks.append(html.escape(plain[start:start+450]))
        else:current+= ('\n' if current else '')+line
    if current:chunks.append(current)
    return chunks


def render_service_document(web_dir: Path, language: str, base: str, demo: bool) -> str:
    language=language if language in {'ru','en'} else 'en'
    copy=json.loads((web_dir/'services/copy.json').read_text(encoding='utf-8'))[language]
    document=(web_dir/'services/index.html').read_text(encoding='utf-8')
    for key,text in copy.items():document=document.replace('{{'+key+'}}',html.escape(text,quote=True))
    groups=[
        ('home','Для дома','For your home',['home','climate','cleaning','property-care'],'M4 12 16 3l12 9M7 10v18h18V10M13 28V17h6v11'),
        ('moving','Жильё и переезд','Homes & moving',['rental','moving'],'M3 9h17v16H3zM20 15h5l4 6v4h-9M7 9V5h9v4M6 25v3m18-3v3'),
        ('documents','Документы','Documents',['documents'],'M8 3h12l6 6v20H8zM20 3v7h6M12 16h10m-10 5h7'),
        ('auto','Автомобиль','Your car',['auto','car-sale'],'m4 18 3-9h18l3 9M3 18h26v9H3zM8 27v3m16-3v3M7 22h3m12 0h3'),
        ('business','Для бизнеса','For business',['business','staff'],'M3 10h26v19H3zM11 10V5h10v5M3 18h26M14 16h4v5h-4z'),
    ]
    cards=''
    for group,ru,en,keys,path in groups:
        cards+=f'<section class="service-group" aria-labelledby="group-{group}"><h3 id="group-{group}"><svg viewBox="0 0 32 32" aria-hidden="true"><path d="{path}"/></svg>{ru if language=="ru" else en}</h3>'
        for key in keys:
            entry=CATEGORIES[key]
            title,description=(entry[0],entry[2]) if language=='ru' else (entry[1],entry[3])
            if key=='car-sale':description=copy['carText']
            if key=='staff':description=copy['staffText']
            action=copy['carCta'] if key=='car-sale' else copy['staffCta'] if key=='staff' else copy['choose']
            cards+=f'<details class="service" id="service-{key}"><summary><span>{html.escape(title)}</span><span class="chevron" aria-hidden="true"></span></summary><div class="service-body"><p>{html.escape(description)}</p><button type="button" class="text-button" data-category="{key}">{html.escape(action)}</button></div></details>'
        cards+='</section>'
    cards+=f'<div class="other-task"><p>{html.escape(copy["otherHelp"])}</p><button type="button" class="text-button" data-category="other">{html.escape(CATEGORIES["other"][0 if language=="ru" else 1])}</button></div>'
    options=''.join(f'<option value="{key}">{html.escape(entry[0 if language=="ru" else 1])}</option>' for key,entry in CATEGORIES.items())
    document=document.replace('{{cards}}',cards).replace('{{options}}',options).replace('{{language}}',language).replace('{{demo}}','true' if demo else 'false')
    tags=''
    if base:
        tags=f'<link rel="canonical" href="{html.escape(base)}/{language}"><link rel="alternate" hreflang="ru" href="{html.escape(base)}/ru"><link rel="alternate" hreflang="en" href="{html.escape(base)}/en"><meta property="og:url" content="{html.escape(base)}/{language}">'
    return document.replace('{{seo}}',tags)
