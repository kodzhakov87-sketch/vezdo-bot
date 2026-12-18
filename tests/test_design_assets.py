import re
from pathlib import Path
from xml.etree import ElementTree

from fontTools.ttLib import TTFont

ROOT=Path(__file__).resolve().parents[1]/'app/web/redesign/assets'


def test_bundled_fonts_cover_real_languages_with_correct_variable_ranges():
    needed={ord(c) for c in 'čćšžđśźРусский язык'}
    body=set()
    for filename in ['font-7.woff2','font-11.woff2','manrope-latin-ext.woff2']:
        font=TTFont(ROOT/filename)
        body.update(font.getBestCmap())
        assert [(a.axisTag,a.minValue,a.maxValue) for a in font['fvar'].axes]==[('wght',200,800)]
    assert needed <= body
    font=TTFont(ROOT/'onest-variable.woff2')
    assert needed <= set(font.getBestCmap())
    assert [(a.axisTag,a.minValue,a.maxValue) for a in font['fvar'].axes]==[('wght',100,900)]
    css=(ROOT/'fonts.css').read_text()
    assert css.count('font-weight: 200 800;')==3
    assert 'font-weight:100 900' in css


def test_semantic_palette_meets_text_and_control_contrast():
    colours=dict(re.findall(r'--([\w-]+):(#(?:[0-9a-f]{6}|[0-9a-f]{3}))(?![0-9a-f])',(ROOT/'tokens.css').read_text()))
    def luminance(value):
        value=value[1:]
        if len(value)==3:value=''.join(c*2 for c in value)
        channels=[int(value[i:i+2],16)/255 for i in [0,2,4]]
        channels=[c/12.92 if c<=.04045 else ((c+.055)/1.055)**2.4 for c in channels]
        return sum(a*b for a,b in zip(channels,[.2126,.7152,.0722]))
    def contrast(first,second):
        a,b=sorted([luminance(colours[first]),luminance(colours[second])])
        return (b+.05)/(a+.05)
    for fg,bg in [('ink','paper'),('muted','paper'),('primary','surface'),('on-primary','primary'),('success','success-bg'),('error','error-bg'),('warning','warning-bg')]:
        assert contrast(fg,bg)>=4.5,(fg,bg,contrast(fg,bg))
    for fg,bg in [('rule','paper'),('rule','surface'),('focus','paper')]:
        assert contrast(fg,bg)>=3,(fg,bg,contrast(fg,bg))


def test_logo_and_favicon_are_paths_not_installed_font_dependencies():
    for filename in ['logo.svg','favicon.svg']:
        root=ElementTree.fromstring((ROOT/filename).read_text())
        assert not root.findall('.//{http://www.w3.org/2000/svg}text')
        assert root.findall('.//{http://www.w3.org/2000/svg}path')
