"""Generate in-place RU/EN dictionaries from the server-rendered service pages."""
from pathlib import Path
from html.parser import HTMLParser
import json,re,ast
ROOT=Path(__file__).resolve().parents[1]/'app/web/redesign'
VOID={'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}
ATTRS={'href','aria-label','aria-current','placeholder','alt','title'}
class Page(HTMLParser):
 def __init__(self,source):
  super().__init__(convert_charrefs=True);self.source=source;self.parts=[];self.inside=False;self.stack=[];self.nodes=[]
 def start(self,tag,attrs,closed=False):
  raw=re.sub(r'\sdata-i18n="[^"]*"','',self.get_starttag_text())
  if tag=='body':self.inside=True
  if self.inside:
   index=len(self.nodes);node={'tag':tag,'attrs':dict(attrs),'texts':[]};self.nodes.append(node)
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
  return {'title':re.search(r'<title>(.*?)</title>',s,re.S)[1],
   'description':re.search(r'<meta name="description" content="([^"]*)"',s)[1],
   'og':dict(re.findall(r'<meta property="(og:[^"]+)" content="([^"]*)"',s)),
   'canonical':re.search(r'<link rel="canonical" href="([^"]+)"',s)[1],
   'alternates':dict(re.findall(r'<link rel="alternate" hreflang="([^"]+)" href="([^"]+)"',s)),
   'schema':json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>',s,re.S)[1])}
def build():
 for suffix,name in [('', 'home'),('/partners','partners')]:
  pages={}
  for lang in ['ru','en']:
   path=ROOT/(lang+suffix)/'index.html';p=Page(path.read_text(encoding='utf-8'));p.feed(p.source);pages[lang]=(path,p)
  ru,en=pages['ru'][1],pages['en'][1]
  assert len(ru.nodes)==len(en.nodes),(name,len(ru.nodes),len(en.nodes))
  pairs=re.findall(r"tr\(('(?:\\.|[^'\\])*')\s*,\s*('(?:\\.|[^'\\])*')\)",(ROOT/'assets/ui.js').read_text(encoding='utf-8'))
  messages=[tuple(ast.literal_eval(v) for v in pair) for pair in pairs]
  catalog={lang:{'entries':{},'head':page.metadata(),'messages':[pair[0 if lang=='ru' else 1] for pair in messages]} for lang,(_,page) in pages.items()}
  for index,(a,b) in enumerate(zip(ru.nodes,en.nodes)):
   assert a['tag']==b['tag'],(name,index,a['tag'],b['tag'])
   assert len(a['texts'])==len(b['texts']),(name,index,a['tag'],a['texts'],b['texts'])
   attrs={attr for attr in ATTRS if a['attrs'].get(attr)!=b['attrs'].get(attr)}
   if a['texts']==b['texts'] and not attrs:continue
   for lang,node in [('ru',a),('en',b)]:catalog[lang]['entries'][str(index)]={'text':node['texts'],'attrs':{attr:node['attrs'].get(attr) for attr in attrs}}
  for path,p in pages.values():path.write_text(''.join(p.parts),encoding='utf-8')
  (ROOT/'assets'/('i18n-'+name+'.json')).write_text(json.dumps(catalog,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
  print(name,len(catalog['ru']['entries']),'translated elements')
if __name__=='__main__':build()
