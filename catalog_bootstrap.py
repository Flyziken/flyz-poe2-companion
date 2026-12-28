"""Download picker data to the existing local catalog; does not update state.json."""
from pathlib import Path
import json, os, time
from urllib.request import Request,urlopen
BASE='https://repoe-fork.github.io/poe2/'
FILES={'gems':'skill_gems.min.json','passives':'passive_skill_trees/Default.min.json','characters':'characters.min.json','ascendancies':'ascendancies.min.json','skills':'skills.min.json','mods':'mods.min.json','bases':'base_items.min.json','uniques':'uniques.min.json','augments':'augments.min.json'}
def download(data_dir,log=print):
    root=Path(data_dir); root.mkdir(parents=True,exist_ok=True)
    for kind,file in FILES.items():
        if (root/('catalog_'+kind+'.json')).exists(): continue
        try:
            with urlopen(Request(BASE+file,headers={'User-Agent':'FlyzPoECompanion/0.2'}),timeout=45) as r: raw=r.read(70_000_001)
            if len(raw)>70_000_000: raise ValueError('large')
            data=json.loads(raw)
            if not isinstance(data,(dict,list)) or not data: raise ValueError('empty')
            out=root/('catalog_'+kind+'.json'); tmp=out.with_suffix('.bootstrap.tmp'); tmp.write_bytes(raw); os.replace(tmp,out)
            if isinstance(data,dict):
                obj=data.get('nodes',data) if kind=='passives' else data
                if isinstance(obj,dict):
                    first=next((v for v in obj.values() if isinstance(v,dict)),{})
                    log(f'{kind}: {len(obj)} records; keys: {list(first)[:30]}')
                    if kind=='gems': log('gem types: '+str(sorted(set(str(x.get('gem_type')) for x in obj.values() if isinstance(x,dict)))))
                else: log(f'{kind}: loaded {len(data)} records')
            else: log(f'{kind}: {len(data)} records; first keys: {list(data[0])[:30] if isinstance(data[0],dict) else []}')
        except Exception as e: log(f'{kind}: {type(e).__name__}')
        time.sleep(1)
if __name__=='__main__':
    download(Path(os.environ.get('FLYZ_POE_DATA', str(Path(os.environ['LOCALAPPDATA'])/'FlyzPoE2Companion' if os.name=='nt' and os.environ.get('LOCALAPPDATA') else Path.home()/'.flyz-poe2-companion'))))
