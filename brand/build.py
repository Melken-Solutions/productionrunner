"""Build vector masters and raster deliverables. Dev dependencies: fonttools brotli cairosvg Pillow."""
from pathlib import Path
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen
from PIL import Image
import cairosvg
import io
import zipfile
ROOT=Path(__file__).resolve().parent
OUT=ROOT.parent/'productionrunner/static/brand'
NAVY='#122F3C';TEAL='#007C80'

def text(value,x,y,size,color,bold=False):
    font=TTFont(ROOT/'source'/('Geist-Bold.woff2' if bold else 'Geist-Regular.woff2'))
    glyphs=font.getGlyphSet();cmap=font.getBestCmap();scale=size/font['head'].unitsPerEm
    paths=[];offset=0
    for char in value:
        name=cmap[ord(char)];pen=SVGPathPen(glyphs);glyphs[name].draw(pen)
        paths.append(f'<path transform="translate({offset} 0)" d="{pen.getCommands()}"/>')
        offset+=glyphs[name].width
    return f'<g fill="{color}" transform="translate({x} {y}) scale({scale} {-scale})">'+''.join(paths)+'</g>'

def mark(primary=NAVY,accent=TEAL,simple=False):
    # Two interlocking letterforms with transparent counters; no backgrounds in the master.
    p='<path d="M0 0H86C130 0 151 26 151 63S127 126 86 126H44V166L0 210V84H85C101 84 109 77 109 63S101 42 85 42H0Z"/>'
    r='<path d="M132 0H207C253 0 278 26 278 63C278 90 266 109 245 119L292 210H240L198 126H152L170 84H207C224 84 234 77 234 63S224 42 207 42H158C153 25 145 12 132 0Z"/>'
    stripes='' if simple else '<path d="M61 166H96L76 210H26Z M111 149H148L120 210H84Z M164 135H202L168 210H130Z"/>'
    return f'<g fill="{primary}">{p}</g><g fill="{accent}">{r}{stripes}</g>'

def svg(body,width,height):
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img"><title>ProductionRunner</title>{body}</svg>'

OUT.mkdir(parents=True,exist_ok=True)
for variant,primary,accent in [('color',NAVY,TEAL),('white','#FFFFFF','#FFFFFF'),('mono','#000000','#000000')]:
    for full in (False,True):
        body='<g transform="translate(4 5) scale(.62)">'+mark(primary,accent)+'</g>'
        body+=text('ProductionRunner',210,75,70,primary,True)
        if full:
            body+=text('Keep production moving.',212,122,34,accent)
            body+=text('by Melken TechWork',212,159,23,primary)
        name=f'productionrunner-{variant}'+('-full' if full else '')
        source=svg(body,920,180 if full else 140)
        (OUT/f'{name}.svg').write_text(source)
        cairosvg.svg2png(bytestring=source.encode(),write_to=str(OUT/f'{name}.png'),output_width=2400)
    source=svg(mark(primary,accent),292,210)
    (OUT/f'productionrunner-mark-{variant}.svg').write_text(source)
icon=svg(f'<rect width="256" height="256" rx="52" fill="{NAVY}"/><g transform="translate(24 53) scale(.71)">'+mark('#FFFFFF','#20B8B8',True)+'</g>',256,256)
(OUT/'productionrunner-icon.svg').write_text(icon)
for size in (32,180,192,512):
    cairosvg.svg2png(bytestring=icon.encode(),write_to=str(OUT/f'productionrunner-{size}.png'),output_width=size,output_height=size)
pixels=cairosvg.svg2png(bytestring=icon.encode(),output_width=256,output_height=256)
Image.open(io.BytesIO(pixels)).save(OUT/'favicon.ico',sizes=[(16,16),(32,32),(48,48),(64,64)])
with zipfile.ZipFile(ROOT/'productionrunner-brand-kit.zip','w',zipfile.ZIP_DEFLATED) as archive:
    for path in OUT.iterdir():archive.write(path,path.name)
    for name in ('README.md','source/FONT-LICENSE.txt'):
        if (ROOT/name).exists():archive.write(ROOT/name,name)
