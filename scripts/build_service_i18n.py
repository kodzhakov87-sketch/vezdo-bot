"""Generate in-place RU/EN dictionaries from the server-rendered service pages."""
from pathlib import Path
from html.parser import HTMLParser
import json,re,ast,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.service_pages import SERVICE_PAGES,PAGE_LANGUAGES
ROOT=Path(__file__).resolve().parents[1]/'app/web/redesign'
VOID={'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}
ATTRS={'href','aria-label','aria-current','placeholder','alt','title'}
class Page(HTMLParser):
 def __init__(self,source):
  super().__init__(convert_charrefs=True);self.source=source;self.parts=[];self.inside=False;self.stack=[];self.nodes=[];self.shared_depth=0
 def start(self,tag,attrs,closed=False):
  raw=re.sub(r'\sdata-i18n="[^"]*"','',self.get_starttag_text())
  if tag=='body':self.inside=True
  if tag in {'header','footer'}:self.shared_depth+=1
  if self.inside:
   index=len(self.nodes);node={'tag':tag,'attrs':dict(attrs),'texts':[],'shared':bool(self.shared_depth)};self.nodes.append(node)
   at=raw.rfind('/>') if closed else raw.rfind('>')
   raw=raw[:at]+f' data-i18n="{index}"'+raw[at:]
   if not closed and tag not in VOID:self.stack.append(index)
  self.parts.append(raw)
 def handle_starttag(self,tag,attrs):self.start(tag,attrs)
 def handle_startendtag(self,tag,attrs):self.start(tag,attrs,True)
 def handle_endtag(self,tag):
  self.parts.append('</'+tag+'>')
  if self.inside and self.stack:
   node=self.nodes[self.stack.pop()];assert node['tag']==tag,(node['tag'],tag)
  if tag=='body':self.inside=False
  if tag in {'header','footer'}:self.shared_depth-=1
 def handle_data(self,data):
  # Preserve source bytes for text; HTMLParser offsets are unnecessary for translations.
  from html import escape
  in_script=not self.inside and ('<script' in ''.join(self.parts[-1:]))
  self.parts.append(data if in_script or not self.inside else escape(data,quote=False))
  if self.inside and self.stack and data.strip():self.nodes[self.stack[-1]]['texts'].append(data)
 def handle_entityref(self,name):self.parts.append('&'+name+';')
 def handle_charref(self,name):self.parts.append('&#'+name+';')
 def handle_decl(self,decl):self.parts.append('<!'+decl+'>')
 def handle_comment(self,data):self.parts.append('<!--'+data+'-->')
 def metadata(self):
  s=self.source
  return {'htmlLang':re.search(r'<html lang="([^"]+)"',s)[1], 'title':re.search(r'<title>(.*?)</title>',s,re.S)[1],
   'description':re.search(r'<meta name="description" content="([^"]*)"',s)[1],
   'og':dict(re.findall(r'<meta property="(og:[^"]+)" content="([^"]*)"',s)),
   'canonical':re.search(r'<link rel="canonical" href="([^"]+)"',s)[1],
   'alternates':dict(re.findall(r'<link rel="alternate" hreflang="([^"]+)" href="([^"]+)"',s)),
   'schema':json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>',s,re.S)[1])}
def build():
 for suffix,name in [('', 'home'),('/partners','partners')]+[('/services/'+p['slug'],'service-'+p['slug']) for p in SERVICE_PAGES]:
  pages={}
  for lang in PAGE_LANGUAGES:
   path=ROOT/(lang+suffix)/'index.html';p=Page(path.read_text(encoding='utf-8'));p.feed(p.source);pages[lang]=(path,p)
  ru=pages['ru'][1]
  for lang,(_,page) in pages.items():assert len(ru.nodes)==len(page.nodes),(name,lang,len(ru.nodes),len(page.nodes))
  pairs=re.findall(r"tr\(('(?:\\.|[^'\\])*')\s*,\s*('(?:\\.|[^'\\])*')\)",(ROOT/'assets/ui.js').read_text(encoding='utf-8'))
  messages=[tuple(ast.literal_eval(v) for v in pair) for pair in pairs]
  me=json.loads((ROOT/'me-translations.json').read_text(encoding='utf-8'))
  catalog={lang:{'entries':{},'head':page.metadata(),'messages':[pair[0] if lang=='ru' else pair[1] if lang=='en' else me[pair[1]] for pair in messages]} for lang,(_,page) in pages.items()}
  for index,a in enumerate(ru.nodes):
   if a.get('shared') or 'data-shell-label' in a['attrs']:continue
   nodes={lang:page.nodes[index] for lang,(_,page) in pages.items()}
   for lang,b in nodes.items():
    assert a['tag']==b['tag'],(name,index,lang,a['tag'],b['tag'])
    assert len(a['texts'])==len(b['texts']),(name,index,lang,a['tag'],a['texts'],b['texts'])
   attrs={attr for attr in ATTRS if any(a['attrs'].get(attr)!=b['attrs'].get(attr) for b in nodes.values())}
   if all(a['texts']==b['texts'] for b in nodes.values()) and not attrs:continue
   for lang,node in nodes.items():catalog[lang]['entries'][str(index)]={'text':node['texts'],'attrs':{attr:node['attrs'].get(attr) for attr in sorted(attrs)}}
  for path,p in pages.values():path.write_text(''.join(p.parts),encoding='utf-8')
  (ROOT/'assets'/('i18n-'+name+'.json')).write_text(json.dumps(catalog,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
  print(name,len(catalog['ru']['entries']),'translated elements')
if __name__=='__main__':build()
