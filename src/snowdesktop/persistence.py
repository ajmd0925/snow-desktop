"""Atomic local JSON looks. Never deserialize executable Python objects."""
import json
import math
from pathlib import Path
import re
from .decorations import Decoration, BOUNDS, ACCESSORIES
from PySide6.QtGui import QColor

ROOT=Path(__file__).resolve().parents[2]
DATA=ROOT/'data'
BUNDLED=ROOT/'looks'
ALLOWED=set(BOUNDS)|{'lights'}


def safe_name(name):
    return re.sub(r'[^\w\-\u3400-\u9fff ]','',str(name))[:48].strip() or '冬夜'


def save(overlay,name='冬夜'):
    DATA.mkdir(exist_ok=True)
    path=DATA/(safe_name(name)+'.json')
    content={
        'version':1,'name':safe_name(name),
        'settings':dict(intensity=overlay.world.intensity,wind=overlay.world.wind,
                        running=overlay.world.running,front_snow=overlay.front_snow,
                        steady_snow=overlay.steady_snow,
                        auto_plow=overlay.scene.auto_plow,visible=overlay.decorations_visible),
        'screen':[overlay.width(),overlay.height()],
        'decorations':[i.to_dict() for i in overlay.scene.items],
    }
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(content,ensure_ascii=False,indent=2),encoding='utf-8')
    tmp.replace(path)
    return path


def finite(value,low,high,default):
    try:
        value=float(value)
        return max(low,min(high,value)) if math.isfinite(value) else default
    except (ValueError,TypeError): return default


def load(overlay,name):
    path=DATA/(safe_name(name)+'.json')
    if not path.exists(): path=BUNDLED/(safe_name(name)+'.json')
    if path.stat().st_size>2_000_000: raise ValueError('布置文件太大')
    data=json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(data,dict) or data.get('version')!=1: raise ValueError('不支持的布置版本')
    settings=data.get('settings',{})
    raw_items=data.get('decorations',[])
    if not isinstance(settings,dict) or not isinstance(raw_items,list): raise ValueError('布置格式无效')
    items=[]; ids=set()
    # Validate the entire scene before replacing the currently displayed one.
    for raw in raw_items[:500]:
        if not isinstance(raw,dict) or raw.get('kind') not in ALLOWED: continue
        params=raw.get('params',{})
        if not isinstance(params,dict): params={}
        params={k:v for k,v in params.items() if isinstance(k,str) and isinstance(v,(str,int,float,bool))}
        if raw['kind'] in ACCESSORIES: params['angle']=finite(params.get('angle',0),-360,360,0)
        for k in ('width','height'):
            if k in params: params[k]=finite(params[k],30,10000,300)
        if 'color' in params and (not isinstance(params['color'],str) or not QColor(params['color']).isValid()):
            params.pop('color')
        if 'direction' in params: params['direction']=1 if finite(params['direction'],-1,1,1)>=0 else -1
        if '_relative_scale' in params: params['_relative_scale']=finite(params['_relative_scale'],.02,12,1)
        for key,valid in [('layout',{'top','around','swag'}),('style',{'round','mini','retro','icicle'}),('animation',{'steady','twinkle','chase'})]:
            if key in params and params[key] not in valid: params.pop(key)
        item=Decoration(raw['kind'],finite(raw.get('x'),-1000,overlay.width()+1000,300),
                        finite(raw.get('y'),-1000,overlay.height()+1000,300),
                        finite(raw.get('scale'),.2,3,1),params=params)
        key=raw.get('id')
        if isinstance(key,str) and key and key not in ids: item.id=key[:64]
        ids.add(item.id)
        item.parent=str(raw.get('parent',''))[:64]
        item.window=str(raw.get('window',''))[:64]
        item.offset_x=finite(raw.get('offset_x'),-10000,10000,0)
        item.offset_y=finite(raw.get('offset_y'),-10000,10000,0)
        item.pinned=item.kind=='ball' and raw.get('pinned',False) is True
        if item.pinned: item.window=''
        items.append(item)
    by_id={i.id:i for i in items}
    for item in items:
        seen={item.id}; parent=item.parent
        while parent:
            if parent in seen or parent not in by_id:
                item.parent=''; break
            seen.add(parent); parent=by_id[parent].parent
    overlay.scene.items=items; overlay.scene.selected=''
    overlay.world.intensity=finite(settings.get('intensity'),0,1,.45)
    overlay.world.wind=finite(settings.get('wind'),-1,1,.2)
    overlay.world.running=bool(settings.get('running',True))
    overlay.front_snow=bool(settings.get('front_snow',False))
    overlay.steady_snow=bool(settings.get('steady_snow',False))
    overlay.scene.auto_plow=bool(settings.get('auto_plow',True))
    overlay.decorations_visible=bool(settings.get('visible',True))
    if not overlay.decorations_visible and overlay.editing:
        overlay.set_editing(False)
    overlay.scene.sync(overlay.scene.windows)
    # Missing bindings retain absolute positions, clamped onto the current screen.
    for i in items:
        if not i.window and not i.parent:
            i.x=max(30,min(overlay.width()-30,i.x))
            i.y=max(40,min(overlay.world.floor_y,i.y))
    overlay.scene.update_children(); overlay.poll_windows(); overlay.selection_changed.emit(); overlay.update()
    return data


def list_looks():
    return sorted({p.stem for folder in (DATA,BUNDLED) for p in folder.glob('*.json') if p.stem!='autosave'})
