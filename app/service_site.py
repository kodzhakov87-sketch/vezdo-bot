"""Service matching landing page and validated requests, using the existing durable outbox."""
from __future__ import annotations
import html
import json
import re
from pathlib import Path
from app.site_config import DEFAULT_COUNTRY, country, country_copy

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
    country_code=value.get('country',DEFAULT_COUNTRY)
    country(country_code)
    category=value.get('category')
    role=value.get('role','client')
    if language not in {'ru','en','me'} or category not in CATEGORIES or role not in {'client','partner'} or value.get('consent') is not True:
        raise ValueError('Invalid selection or consent')
    context=value.get('page_context','home')
    if context!='home':
        from app.service_pages import SERVICE_BY_SLUG
        if not isinstance(context,str) or context not in SERVICE_BY_SLUG or SERVICE_BY_SLUG[context]['category']!=category or role!='client':
            raise ValueError('Invalid service page')
    payment=value.get('payment','discuss')
    if payment not in {'discuss','cash','invoice'}:raise ValueError('Invalid payment')
    fields={}
    for key,maximum,required in [('name',100,role=='partner'),('contact',180,True),('city',100,True),('message',2400,True),('timing',160,False),('budget',100,False),('details',700,False)]:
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
    return {'kind':'service','service':'custom','platform':'services','language':language,'country':country_code,'category':category,'role':role,'answers':fields,'consent':True,'attribution':source}


def notification_messages(identifier: str, value: dict) -> list[str]:
    lines=['<b>'+('ТЕСТ · ' if value.get('test') else '')+'VEZDOM · '+('Партнёрство' if value['role']=='partner' else CATEGORIES[value['category']][0])+'</b>', 'Заявка <code>'+html.escape(identifier)+'</code>', 'Язык: '+value['language'].upper()]
    lines.append('Страна: '+html.escape(country_copy('ru',value.get('country',DEFAULT_COUNTRY))['name']))
    if value['role']=='partner':lines.append('<b>Направление:</b> '+html.escape(CATEGORIES[value['category']][0]))
    labels={'name':'Имя','contact':'Контакт','city':'Город','message':'Задача','timing':'Когда нужно','budget':'Бюджет','details':'Уточнения','payment':'Предпочтительная оплата'}
    for key,text in value['answers'].items():
        if text:lines.append('<b>'+labels[key]+':</b> '+html.escape(text))
    lines.append('Согласие на связь: да. Передачу контактов исполнителю согласовать с клиентом.')
    lines.append('<a href="https://vezdom.com/ru/manager#request-'+html.escape(identifier,quote=True)+'">Открыть заявки VEZDOM</a>')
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


def render_service_document(web_dir: Path, language: str, base: str, demo: bool, *, partners=False, attachments=False, staging=False, verification="", service_slug=None) -> str:
    language=language if language in {'ru','en','me'} else 'en'
    path=web_dir/'redesign'/language
    if partners:path=path/'partners'
    if service_slug:path=path/'services'/service_slug
    document=(path/'index.html').read_text(encoding='utf-8')
    # The four archive pages retain their own canonical, alternate and structured data.
    document=re.sub(r'<html lang="([^"]+)">',lambda m:'<html lang="'+m[1]+'" translate="no">',document,count=1)
    document=document.replace('<body ', '<body data-demo="'+str(demo).lower()+'" data-staging="'+str(staging).lower()+'" data-attachments="'+('ready' if attachments else 'disabled')+'" ',1)
    if verification:
        document=document.replace('</head>', '<meta name="google-site-verification" content="'+html.escape(verification, quote=True)+'">\n</head>',1)
    if demo or staging:
        note=('ТЕСТОВАЯ СРЕДА. Заявки помечены ТЕСТ и отправляются менеджеру.' if staging else 'Локальный предпросмотр. Заявки не отправляются менеджеру.') if language=='ru' else ('STAGING. Requests are labelled TEST and delivered to the manager.' if staging else 'Local preview. Requests are not sent to the manager.')
        if language=='me':note='TESTNO OKRUŽENJE. Zahtjevi su označeni kao TEST i šalju se menadžeru.' if staging else 'Lokalni prikaz. Zahtjevi se ne šalju menadžeru.'
        document=document.replace('<main ', '<div class="environment-note">'+note+'</div><main ',1)
    return document
