"""Rebuild the original winter mark: python assets/generate_icon.py."""
import math
from pathlib import Path
from PIL import Image, ImageDraw


SIZES=(16,24,32,48,64,128,256)


def winter_mark(size):
    # Draw each frame separately so the small marks have fewer branches.
    factor=4
    image=Image.new('RGBA',(size*factor,size*factor))
    draw=ImageDraw.Draw(image)
    def point(x,y): return ((.5+x)*size*factor,(.5+y)*size*factor)
    draw.ellipse((*point(-.47,-.47),*point(.47,.47)),fill='#17364B')
    width=max(1,round(size*factor*(.06 if size<=32 else .044)))
    def stroke(a,b):
        draw.line((point(*a),point(*b)),fill='#E5F4FF',width=width)
        r=width/2
        for end in (a,b):
            x,y=point(*end); draw.ellipse((x-r,y-r,x+r,y+r),fill='#E5F4FF')
    for ray in range(6):
        angle=ray*math.pi/3-math.pi/2
        def rotate(x,y):
            return (math.cos(angle)*x-math.sin(angle)*y,
                    math.sin(angle)*x+math.cos(angle)*y)
        stroke((0,0),rotate(.32,0))
        for at in ((.21,) if size<=32 else (.17,.25)):
            for side in (-1,1): stroke(rotate(at,0),rotate(at+.065,side*.075))
    r=size*factor*.045
    cx,cy=point(0,0); draw.ellipse((cx-r,cy-r,cx+r,cy+r),fill='#E8C36A')
    return image.resize((size,size),Image.Resampling.LANCZOS)


if __name__=='__main__':
    frames=[winter_mark(size) for size in SIZES]
    frames[-1].save(Path(__file__).with_name('snow-desktop.ico'),format='ICO',
                    sizes=[(s,s) for s in SIZES],append_images=frames[:-1])
