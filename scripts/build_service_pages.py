"""Build service landing pages and Montenegrin core pages from shared templates."""
from pathlib import Path
from html.parser import HTMLParser
from html import escape
import sys,re,json,ast
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.service_pages import SERVICE_PAGES,PAGE_LANGUAGES,HTML_LANGUAGES,HREFLANGS
from app.service_site import CATEGORIES
from app.site_config import DEFAULT_COUNTRY, country, country_copy
from app.site_shell import apply_shell
ROOT=Path(__file__).resolve().parents[1]/'app/web/redesign'
ME=json.loads((ROOT/'me-translations.json').read_text(encoding='utf-8'))
VERSION='20261205-accounts'

def market_metadata(s,lang):
 copy=country_copy(lang)
 s=re.sub(r'<meta property="og:image:alt" content="[^"]*">',lambda _:'<meta property="og:image:alt" content="'+escape(copy['og_alt'],quote=True)+'">',s)
 def city(match):
  tag=match[0]
  return re.sub(r'placeholder="[^"]*"',lambda _:'placeholder="'+escape(copy['city_example'],quote=True)+'"',tag)
 return re.sub(r'<input\b[^>]*name="city"[^>]*>',city,s)
def clean(s):
 s=re.sub(r'\sdata-i18n="[^"]*"','',s)
 for tag in ['section','div','p','span','a']:
  s=re.sub(r'<'+tag+r'\b[^>]*\bhidden\b[^>]*data-editor="[^"]+"[^>]*>.*?</'+tag+'>','',s,flags=re.S)
 return s
class Localise(HTMLParser):
 def __init__(self):super().__init__(convert_charrefs=True);self.body=False;self.out=[]
 def handle_starttag(self,tag,attrs):
  if tag=='body':self.body=True
  if not self.body:self.out.append(self.get_starttag_text());return
  pairs=[]
  for k,v in attrs:
   if v is not None and k in ['aria-label','placeholder','alt','title']:v=ME.get(v.strip(),v)
   pairs.append(k if v is None else k+'="'+escape(v,quote=True)+'"')
  self.out.append('<'+tag+(' '+' '.join(pairs) if pairs else '')+'>')
 def handle_startendtag(self,tag,attrs):
  self.handle_starttag(tag,attrs);self.out[-1]=self.out[-1][:-1]+'/>'
 def handle_endtag(self,tag):
  self.out.append('</'+tag+'>')
  if tag=='body':self.body=False
 def handle_data(self,data):
  if not self.body:self.out.append(data);return
  text=data.strip()
  if text in ME:data=data[:len(data)-len(data.lstrip())]+ME[text]+data[len(data.rstrip()):]
  elif text and text not in {'VEZDO','VEZDOM','M','RU','EN','ME','WhatsApp','Telegram','@kodzha555','+382 68 414 264','+382… / name@email.com / @username'}:raise ValueError('Missing Montenegrin translation: '+text)
  self.out.append(escape(data,quote=False))
 def handle_decl(self,decl):self.out.append('<!'+decl+'>')
 def handle_comment(self,data):self.out.append('<!--'+data+'-->')
def language_links(s,lang,suffix):
 links='<div class="langs" aria-label="'+{'ru':'Язык','en':'Language','me':'Jezik'}[lang]+'">'+''.join('<a lang="'+HTML_LANGUAGES[l]+'" href="/'+l+suffix+'"'+(' aria-current="page"' if l==lang else '')+'>'+('ME' if l=='me' else l.upper())+'</a>' for l in PAGE_LANGUAGES)+'</div>'
 s=re.sub(r'<div class="langs"[^>]*>.*?</div>',lambda _:links,s,count=1,flags=re.S)
 s=re.sub(r'<link rel="alternate"[^>]*>','',s)
 alternates=''.join('<link rel="alternate" hreflang="'+HREFLANGS[l]+'" href="https://vezdom.com/'+l+suffix+'">' for l in PAGE_LANGUAGES)
 return s.replace('</head>',alternates+'<link rel="alternate" hreflang="x-default" href="https://vezdom.com/en'+suffix+'">\n</head>',1)
def head(s,lang,suffix,title,description,faq,service=None):
 url='https://vezdom.com/'+lang+suffix
 s=re.sub(r'<html lang="[^"]*"[^>]*>','<html lang="'+HTML_LANGUAGES[lang]+'">',s,count=1)
 s=re.sub(r'<title>.*?</title>',lambda _:'<title>'+escape(title)+'</title>',s,count=1,flags=re.S)
 for selector,value in [('name="description"',description),('property="og:title"',title),('property="og:description"',description),('property="og:url"',url)]:
  s=re.sub(r'<meta '+selector+r' content="[^"]*">',lambda _:'<meta '+selector+' content="'+escape(value,quote=True)+'">',s,count=1)
 s=re.sub(r'<link rel="canonical" href="[^"]*">','<link rel="canonical" href="'+url+'">',s,count=1)
 s=re.sub(r'<meta property="og:image:alt" content="[^"]*">','<meta property="og:image:alt" content="VEZDOM — services and specialists in Montenegro">',s,count=1)
 graph=[{'@type':'Organization','@id':'https://vezdom.com/#organization','name':'VEZDOM','url':'https://vezdom.com','telephone':country()['phone'],'email':country()['email']},{'@type':'FAQPage','inLanguage':HTML_LANGUAGES[lang],'mainEntity':[{'@type':'Question','name':q,'acceptedAnswer':{'@type':'Answer','text':a}} for q,a in faq]}]
 if service:
  graph += [{'@type':'Service','name':service,'serviceType':{'ru':'Подбор исполнителя','en':'Provider matching','me':'Pronalaženje izvođača'}[lang],'areaServed':{'@type':'Country','name':country()['schema_name']},'provider':{'@id':'https://vezdom.com/#organization'},'url':url},{'@type':'BreadcrumbList','itemListElement':[{'@type':'ListItem','position':1,'name':{'ru':'Главная','en':'Home','me':'Početna'}[lang],'item':'https://vezdom.com/'+lang},{'@type':'ListItem','position':2,'name':service,'item':url}]}]
 data=json.dumps({'@context':'https://schema.org','@graph':graph},ensure_ascii=False).replace('</','<\\/')
 s=re.sub(r'<script type="application/ld\+json">.*?</script>',lambda _:'<script type="application/ld+json">'+data+'</script>',s,count=1,flags=re.S)
 return market_metadata(language_links(s,lang,suffix),lang)
def assets(s,lang):
 s=re.sub(r'<input\b[^>]*name="country"[^>]*>','',s)
 s=re.sub(r'(<form\b[^>]*id="request-form"[^>]*>)',lambda m:m[1]+'<input type="hidden" name="country" value="'+DEFAULT_COUNTRY+'">',s,count=1)
 s=re.sub(r'<script defer src="/assets/site-config\.js[^\"]*"></script>','',s)
 s=re.sub(r'(<script\b)',lambda m:'<script defer src="/assets/site-config.js?v='+VERSION+'"></script>'+m[1],s,count=1)
 s=re.sub(r'<link rel="stylesheet" href="/assets/customer-accounts\.css[^"]*">','',s)
 s=s.replace('</head>','<link rel="stylesheet" href="/assets/customer-accounts.css?v='+VERSION+'"></head>',1)
 s=re.sub(r'<script defer src="/assets/motion\.js[^\"]*"></script>','',s)
 s=re.sub(r'<meta name="(?:theme-color|apple-mobile-web-app-status-bar-style)"[^>]*>','',s)
 s=s.replace('</head>','<meta name="theme-color" content="#faf8f2"><meta name="apple-mobile-web-app-status-bar-style" content="default"></head>',1)
 s=re.sub(r'/assets/(ui\.js|design\.css|analytics\.js)(?:\?[^"\s]+)?',lambda m:'/assets/'+m[1]+'?v='+VERSION,s)
 s=re.sub(r'<script defer src="/assets/me-ui\.js[^\"]*"></script>','',s)
 s=re.sub(r'<script defer src="/assets/header\.js[^\"]*"></script>','',s)
 s=re.sub(r'<meta property="og:image" content="[^"]*">','<meta property="og:image" content="https://vezdom.com/assets/og-vezdom-20261203.png">',s)
 s=re.sub(r'<meta property="og:image:alt" content="[^"]*">','<meta property="og:image:alt" content="VEZDOM — services and specialists in Montenegro">',s)
 s=re.sub(r'<meta (?:property|name)="(?:og:image:(?:width|height|type)|twitter:[^"]+)"[^>]*>','',s)
 s=s.replace('</head>','<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta property="og:image:type" content="image/png"><meta name="twitter:card" content="summary_large_image"><meta name="twitter:image" content="https://vezdom.com/assets/og-vezdom-20261203.png"></head>',1)
 return market_metadata(s.replace('<script defer src="/assets/ui.js','<script defer src="/assets/header.js?v='+VERSION+'"></script><script defer src="/assets/me-ui.js?v='+VERSION+'"></script><script defer src="/assets/motion.js?v='+VERSION+'"></script><script defer src="/assets/ui.js',1),lang)
def faq_from(s):return [(re.sub('<[^>]+>','',q),re.sub('<[^>]+>','',a)) for q,a in re.findall(r'<details><summary[^>]*>(.*?)</summary><p>(.*?)</p></details>',s,re.S)]
def write(path,text):
 if path.suffix=='.html':
  parts=path.relative_to(ROOT).parts
  text=apply_shell(text,parts[0],'/'+ '/'.join(parts[:-1]))
  before,separator,after=text.partition('</head>')
  text=re.sub(r'\n[ \t]*\n+', '\n',before)+separator+after
 path.parent.mkdir(parents=True,exist_ok=True);path.write_text(text,encoding='utf-8')
core={}
for suffix in ['', '/partners']:
 for lang in ['ru','en']:
  p=ROOT/(lang+suffix)/'index.html';s=clean(p.read_text(encoding='utf-8'));s=language_links(s,lang,suffix);s=assets(s,lang)
  for page in SERVICE_PAGES:
   s=re.sub(r'<a class="tile" href="[^"]*" data-category="'+page['category']+'"',lambda _:'<a class="tile" href="/'+lang+'/services/'+page['slug']+'" data-category="'+page['category']+'"',s)
  if suffix:
   s=re.sub(r'<section id="request"[^>]*>.*?</section>','',s,flags=re.S)
   s=s.replace('href="#request"','href="/'+lang+'/sign-in?intent=provider"')
  core[(lang,suffix)]=s;write(p,s)
 source=core[('en',suffix)]
 source=re.sub(r'<header\b[^>]*>.*?</header>','<header></header>',source,flags=re.S)
 source=re.sub(r'<footer\b[^>]*>.*?</footer>','<footer></footer>',source,flags=re.S)
 source=re.sub(r'<aside class="cookies"[^>]*>.*?</aside>','',source,flags=re.S)
 source=re.sub(r'<dialog\b[^>]*id="privacy"[^>]*>.*?</dialog>','<dialog id="privacy"></dialog>',source,flags=re.S)
 parser=Localise();parser.feed(source);s=''.join(parser.out)
 s=s.replace('data-language="en"','data-language="me"').replace('href="/en','href="/me')
 title='Postanite partner VEZDOM-a u Crnoj Gori' if suffix else 'Pronalaženje stručnjaka i usluga u Crnoj Gori | VEZDOM'
 desc='Ponudite usluge klijentima VEZDOM-a. Navedite oblast i gradove rada. Sa menadžerom dogovorite proviziju i prosljeđivanje zahtjeva.' if suffix else 'VEZDOM je servis za pronalaženje stručnjaka u Crnoj Gori. Pošaljite besplatan zahtjev i sa menadžerom razjasnite zadatak, ponudu i uslove.'
 s=head(s,'me',suffix,title,desc,faq_from(s));core[('me',suffix)]=s;write(ROOT/('me'+suffix)/'index.html',s)
ui_pairs=re.findall(r"tr\(('(?:\\.|[^'\\])*')\s*,\s*('(?:\\.|[^'\\])*')\)",(ROOT/'assets/ui.js').read_text(encoding='utf-8'))
ui_messages={ast.literal_eval(pair[1]):ME[ast.literal_eval(pair[1])] for pair in ui_pairs}
write(ROOT/'assets/me-ui.js','window.vezdomLocale='+json.dumps(ui_messages,ensure_ascii=False,separators=(',',':'))+';\n')
labels={
 'home':['Главная','Home','Početna'],
 'service':['Подбор исполнителя · Черногория','Provider matching · Montenegro','Pronalaženje izvođača · Crna Gora'],
 'request':['Описать задачу','Describe my task','Opišite zadatak'],
 'manager':['Связаться с менеджером','Contact a manager','Kontaktirajte menadžera'],
 'free':['Подбор для вас бесплатный. Комиссию платит исполнитель.','Finding a provider is free for you. The provider pays our commission.','Za vas je pronalaženje izvođača besplatno. Proviziju plaća izvođač.'],
 'needs':['Что указать в заявке','What to include','Šta navesti u zahtjevu'],
 'scope':['С чем поможем','What we can help with','Kako možemo pomoći'],
 'terms':['Что важно согласовать','What to agree in advance','Šta dogovoriti unaprijed'],
 'process':['Как подбираем исполнителя','How matching works','Kako pronalazimo izvođača'],
 'steps':[['Опишите задачу и город. Менеджер уточнит детали.','Describe the task and town. Your manager clarifies the details.','Opišite zadatak i grad. Menadžer će razjasniti detalje.'],['Проверим специализацию и доступность исполнителя.','We check provider specialisation and availability.','Provjeravamo specijalizaciju i dostupnost izvođača.'],['Согласуйте предложение и условия до начала работ.','Agree the proposal and terms before work starts.','Dogovorite ponudu i uslove prije početka rada.']],
 'faq':['Вопросы по услуге','Service questions','Pitanja o usluzi'],
 'related':['Все направления VEZDOM','All VEZDOM services','Sve usluge VEZDOM-a']}
for page in SERVICE_PAGES:
 for i,lang in enumerate(PAGE_LANGUAGES):
  s=core[(lang,'')];suffix='/services/'+page['slug']
  req=re.search(r'<section\b[^>]*id="request"[^>]*>.*?</section>',s,re.S)[0]
  select=re.search(r'<select name="category"[^>]*>.*?</select>',req,re.S)[0]
  selected=re.sub(r'\sselected(?:="[^"]*")?','',select)
  selected=selected.replace('value="'+page['category']+'"','value="'+page['category']+'" selected',1)
  req=req.replace(select,selected.replace('<select ','<select disabled '))
  custom=page['faq'][0][0][i]
  placeholder=['Опишите задачу, объём работ и желаемый результат.','Describe the task, scope and desired result.','Opišite zadatak, obim posla i željeni rezultat.'][i]
  req=re.sub(r'(<textarea name="message"[^>]*placeholder=")[^"]*',lambda m:m[1]+escape(placeholder,quote=True),req,count=1)
  faq=[(q[i],a[i]) for q,a in page['faq']]+[faq_from(core[(lang,'')])[j] for j in [0,1,3]]
  li=lambda items:''.join('<li>'+escape(item[i])+'</li>' for item in items)
  hero='<nav class="wrap breadcrumbs" aria-label="'+['Навигационная цепочка','Breadcrumb','Putanja'][i]+'"><a href="/'+lang+'">'+labels['home'][i]+'</a><span aria-current="page">'+escape(page['name'][i])+'</span></nav>'
  hero+='<section class="wrap band service-hero"><div><h1><span class="eyebrow" style="display:block">'+labels['service'][i]+'</span>'+escape(page['name'][i])+'</h1><p class="lead">'+escape(page['lead'][i])+'</p><div class="actions"><a class="btn" href="#request">'+labels['request'][i]+'</a><button class="line" type="button" data-manager>'+labels['manager'][i]+'</button></div><p class="note">'+labels['free'][i]+'</p></div><aside class="service-summary"><h2>'+labels['needs'][i]+'</h2><ul>'+li(page['needs'])+'</ul></aside></section>'
  scope='<section class="wrap band split service-scope"><div><h2>'+labels['scope'][i]+'</h2><ul class="service-list">'+li(page['scope'])+'</ul></div><aside><h3>'+labels['terms'][i]+'</h3><p>'+escape(page['note'][i])+'</p></aside></section>'
  process='<section class="wash band"><div class="wrap"><h2>'+labels['process'][i]+'</h2><ol class="steps">'+''.join('<li><p>'+escape(step[i])+'</p></li>' for step in labels['steps'])+'</ol></div></section>'
  questions='<section class="wrap band split service-faq"><div><h2>'+labels['faq'][i]+'</h2></div><div>'+''.join('<details><summary>'+escape(q)+'</summary><p>'+escape(a)+'</p></details>' for q,a in faq)+'</div></section>'
  links=''
  for other in SERVICE_PAGES:
   short=CATEGORIES[other['category']][i if i<2 else 1]
   if lang=='me':short=ME.get(short,short)
   links+='<a href="/'+lang+'/services/'+other['slug']+'"'+(' aria-current="page"' if page['slug']==other['slug'] else '')+'>'+escape(short)+'</a>'
  related='<section class="wrap band"><h2>'+labels['related'][i]+'</h2><nav class="service-nav" aria-label="'+labels['related'][i]+'">'+links+'</nav></section>'
  s=re.sub(r'(<main\b[^>]*>).*?(</main>)',lambda m:m[1]+hero+scope+process+req+questions+related+m[2],s,count=1,flags=re.S)
  s=s.replace('data-screen="home"','data-screen="service" data-service-slug="'+page['slug']+'" data-service-category="'+page['category']+'" data-i18n-catalog="service-'+page['slug']+'"')
  s=head(s,lang,suffix,page['title'][i]+' | VEZDOM',page['lead'][i],faq,service=page['name'][i])
  write(ROOT/(lang+suffix)/'index.html',s)
from xml.sax.saxutils import escape as xml_escape
suffixes=['','/partners']+['/services/'+p['slug'] for p in SERVICE_PAGES]
urls=[]
for lang in PAGE_LANGUAGES:
 for suffix in suffixes:
  loc='https://vezdom.com/'+lang+suffix
  links=''.join('<xhtml:link rel="alternate" hreflang="'+HREFLANGS[l]+'" href="'+xml_escape('https://vezdom.com/'+l+suffix)+'"/>' for l in PAGE_LANGUAGES)
  urls.append('<url><loc>'+xml_escape(loc)+'</loc>'+links+'</url>')
write(ROOT/'sitemap.xml','<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">'+''.join(urls)+'</urlset>\n')
print('Built 36 service pages and 6 core pages')
