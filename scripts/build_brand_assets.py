"""Rebuild outlined brand assets from bundled licensed fonts, without network."""
from io import BytesIO
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from PIL import Image, ImageDraw, ImageFont

ROOT=Path(__file__).resolve().parents[1]/'app/web/redesign/assets'
PRIMARY='#143e35'
PAPER='#faf8f2'
GOLD='#987637'


def face(filename):
    font=instantiateVariableFont(TTFont(ROOT/filename),{'wght':500},inplace=False)
    font.flavor=None
    buffer=BytesIO();font.save(buffer);buffer.seek(0)
    return font,buffer


BODY,BODY_BYTES=face('font-11.woff2')
HEADING,HEADING_BYTES=face('onest-variable.woff2')


def outline(font,text,size,x,y,spacing=0):
    glyphs=font.getGlyphSet();mapping=font.getBestCmap();scale=size/font['head'].unitsPerEm
    pen=SVGPathPen(glyphs)
    for char in text:
        name=mapping[ord(char)]
        glyphs[name].draw(TransformPen(pen,(scale,0,0,-scale,x,y)))
        x+=glyphs[name].width*scale+spacing
    return pen.getCommands()


def wordmark():
    word=outline(BODY,'VEZDO',23,4,30,3)
    monogram=outline(HEADING,'M',28,111,32)
    return f'<path fill="currentColor" d="{word}"/><rect x="104" y="2" width="40" height="40" rx="10" fill="none" stroke="{GOLD}"/><path fill="{GOLD}" d="{monogram}"/>'


def raster_logo(draw,x,y,scale=1,colour=PRIMARY):
    font=ImageFont.truetype(BytesIO(BODY_BYTES.getvalue()),size=round(23*scale))
    cursor=x+4*scale
    for char in 'VEZDO':
        draw.text((cursor,y+30*scale),char,font=font,fill=colour,anchor='ls')
        cursor+=draw.textlength(char,font=font)+3*scale
    draw.rounded_rectangle((x+104*scale,y+2*scale,x+144*scale,y+42*scale),radius=10*scale,outline=GOLD,width=max(1,round(scale)))
    draw.text((x+111*scale,y+32*scale),'M',font=ImageFont.truetype(BytesIO(HEADING_BYTES.getvalue()),size=round(28*scale)),fill=GOLD,anchor='ls')


def main():
    logo=wordmark()
    (ROOT/'logo.svg').write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 148 44" role="img" aria-label="VEZDOM">{logo}</svg>\n',encoding='utf-8')
    m=outline(HEADING,'M',41,14,47)
    (ROOT/'favicon.svg').write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="14" fill="{PRIMARY}"/><rect x="6" y="6" width="52" height="52" rx="10" fill="none" stroke="#e5be79"/><path d="{m}" fill="#e5be79"/></svg>\n',encoding='utf-8')
    image=Image.new('RGB',(180,180),PRIMARY);draw=ImageDraw.Draw(image)
    draw.rounded_rectangle((17,17,163,163),radius=28,outline='#e5be79',width=3)
    draw.text((90,92),'M',font=ImageFont.truetype(BytesIO(HEADING_BYTES.getvalue()),size=118),fill='#e5be79',anchor='mm')
    image.save(ROOT/'apple-touch-icon.png')
    for language,lines in {'ru':['Услуги и специалисты','в Черногории'],'en':['Services & specialists','in Montenegro'],'me':['Usluge i stručnjaci','u Crnoj Gori']}.items():
        image=Image.new('RGB',(1200,630),PAPER);draw=ImageDraw.Draw(image)
        draw.rectangle((0,0,1200,12),fill=PRIMARY)
        draw.rounded_rectangle((64,64,1136,566),radius=28,outline='#819387',width=2)
        raster_logo(draw,106,96,1.5)
        heading=ImageFont.truetype(BytesIO(HEADING_BYTES.getvalue()),size=62)
        for index,line in enumerate(lines):draw.text((110,250+index*86),line,font=heading,fill=PRIMARY)
        draw.text((110,474),'vezdom.com',font=ImageFont.truetype(BytesIO(BODY_BYTES.getvalue()),size=30),fill=PRIMARY)
        image.save(ROOT/f'og-vezdom-{language}.png',optimize=True)
    # Keep the former URL functional for previously shared previews.
    (ROOT/'og-vezdom-20261203.png').write_bytes((ROOT/'og-vezdom-en.png').read_bytes())
    paths=''.join(f'<path d="{outline(HEADING,line,62,110,300+i*86)}" fill="{PRIMARY}"/>' for i,line in enumerate(['Services & specialists','in Montenegro']))
    (ROOT/'og-vezdom-20261203.svg').write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 630"><rect width="1200" height="630" fill="{PAPER}"/><g transform="translate(106 96) scale(1.5)" color="{PRIMARY}">{logo}</g>{paths}</svg>\n',encoding='utf-8')


if __name__=='__main__':main()
