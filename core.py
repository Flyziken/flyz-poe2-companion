"""Pure parsing and comparison for copied PoE 2 item text."""
import re, json, hashlib
SLOTS = ['Weapon 1','Offhand 1','Weapon 2','Offhand 2','Weapon 3','Offhand 3','Helmet','Body Armour','Gloves','Boots','Belt','Amulet','Ring 1','Ring 2']
SEP = re.compile(r'^-{4,}$')
def clean(text):
    return re.sub(r'\([^)]*\)', '', text)
def matchnum(pattern,text):
    m=re.search(pattern,text,re.I|re.M)
    return float(m.group(1)) if m else None
def two_handed(cls):
    c=cls.lower()
    return any(w in c for w in ('two hand','two-hand','bow','staff','stave','crossbow','talisman'))
def slots_for(cls):
    c=cls.lower()
    if 'ring' in c: return ['Ring 1','Ring 2']
    if any(w in c for w in ('shield','buckler','focus','quiver')): return [s for s in SLOTS if s.startswith('Offhand')]
    if any(w in c for w in ('sword','axe','mace','bow','staff','stave','dagger','spear','crossbow','wand','sceptre','talisman','flail','claw')): return [s for s in SLOTS if s.startswith('Weapon') or s.startswith('Offhand') and not two_handed(cls)]
    for w,s in [('helmet','Helmet'),('body armour','Body Armour'),('glove','Gloves'),('boot','Boots'),('belt','Belt'),('amulet','Amulet')]:
        if w in c: return [s]
    return []
def is_poe_item(raw):
    # Require a complete recognizable clipboard header, not just an Item Class prefix.
    if not isinstance(raw,str) or len(raw)>30000: return False
    lines=raw.strip().replace('\r\n','\n').splitlines()
    if len(lines)<4 or not re.fullmatch(r'Item Class: [^\r\n]{1,100}',lines[0]): return False
    if not re.fullmatch(r'Rarity: (Normal|Magic|Rare|Unique|Currency|Gem|Divination Card|Quest|Relic)',lines[1]): return False
    return bool(lines[2].strip() and any(SEP.fullmatch(l.strip()) for l in lines[3:]))
def parse_item(raw):
    raw=raw.strip().replace('\r\n','\n')
    if not is_poe_item(raw): raise ValueError('Valid PoE 2 item text required.')
    sections=re.split(r'(?m)^-{4,}\s*$',raw)
    head=[l.strip() for l in sections[0].splitlines() if l.strip()]
    cls=head[0].split(':',1)[1].strip()
    rarity=next((l.split(':',1)[1].strip() for l in head if l.startswith('Rarity:')),'Unknown')
    names=[l for l in head[1:] if not l.startswith('Rarity:') and not l.startswith('You cannot use this item.')]
    if not names and len(sections)>1 and any(l.startswith('You cannot use this item.') for l in head):
        names=[l.strip() for l in sections[1].splitlines() if l.strip()]
    name=names[0] if names else cls
    base=names[1] if len(names)>1 else name
    text=clean(raw)
    props={}
    for prop,key in [('Physical Damage','physical'),('Fire Damage','fire_damage'),('Cold Damage','cold_damage'),('Lightning Damage','lightning_damage'),('Chaos Damage','chaos_damage')]:
        m=re.search(r'^'+prop+r':\s*([\d.]+)\s*[-–]\s*([\d.]+)',text,re.M|re.I)
        if m: props[key]=[float(m[1]),float(m[2])]
    # Elemental Damage often contains multiple unnamed damage ranges.
    m=re.search(r'^Elemental Damage:\s*([^\n]+)',text,re.M|re.I)
    if m: props['elemental_ranges']=[[float(a),float(b)] for a,b in re.findall(r'([\d.]+)\s*[-–]\s*([\d.]+)',m[1])]
    for label,key in [('Attacks per Second','aps'),('Critical Hit Chance','crit'),('Quality','quality'),('Armour','armour'),('Evasion Rating','evasion'),('Energy Shield','es'),('Item Level','ilvl'),('Level','gem_level'),('Tier','tier'),('Spirit','spirit')]:
        v=matchnum(r'^'+label+r':\s*\+?([\d.]+)',text)
        if v is not None: props[key]=v
    for label,key in [('Sockets','sockets'),('Grants Skill','granted_skill')]:
        m=re.search(r'^'+label+r':\s*(.+)$',raw,re.M|re.I)
        if m: props[key]=m[1].strip()
    if 'physical' in props and 'aps' in props: props['pdps']=round(sum(props['physical'])/2*props['aps'],2)
    if 'aps' in props:
        elem=props.get('elemental_ranges') or [props[k] for k in ('fire_damage','cold_damage','lightning_damage') if k in props]
        if elem: props['edps']=round(sum(sum(x)/2 for x in elem)*props['aps'],2)
    mods=[]
    pending=None
    for line in raw.splitlines():
        line=line.strip()
        if line.startswith('{') and 'Modifier' in line:
            m=re.search(r'Tier:\s*(\d+)',line)
            pending={'header':line,'tier':int(m[1]) if m else None,'lines':[]}
            mods.append(pending)
        elif pending:
            if SEP.match(line) or not line: pending=None
            else: pending['lines'].append(line)
    # Only explicit additive stats; not final character sheet totals.
    stats={}
    for key,pat in [('life',r'\+([\d]+) to maximum Life'),('str',r'\+([\d]+) to Strength'),('dex',r'\+([\d]+) to Dexterity'),('int',r'\+([\d]+) to Intelligence'),('movement',r'^([\d]+)% increased Movement Speed\s*$'),('spirit',r'\+([\d]+) to Spirit')]:
        nums=re.findall(pat,text,re.I|re.M)
        if nums: stats[key]=sum(map(int,nums))
    for key in ['str','dex','int']:
        vals=re.findall(r'\+([\d]+) to all Attributes',text,re.I)
        if vals: stats[key]=stats.get(key,0)+sum(map(int,vals))
    for key,label in [('melee_levels','Melee'),('attack_levels','Attack'),('spell_levels','Spell'),('all_skill_levels','Skill')]:
        vals=re.findall(r'\+(\d+) to Level of all '+label+(r' Skills' if key!='all_skill_levels' else r's')+r'\s*$',text,re.I|re.M)
        if vals: stats[key]=sum(map(int,vals))
    for key in ['fire','cold','lightning','chaos']:
        vals=re.findall(r'\+([\d]+)% to '+key+r' Resistance\s*$',text,re.I|re.M)
        if key!='chaos': vals+=re.findall(r'\+([\d]+)% to all Elemental Resistances\s*$',text,re.I|re.M)
        if vals: stats[key]=sum(map(int,vals))
    req={}
    for line in text.splitlines():
        if line.startswith('Requires:'):
            for pat,k in [(r'Level\s+(\d+)','level'),(r'(\d+)\s*Str','str'),(r'(\d+)\s*Dex','dex'),(r'(\d+)\s*Int','int')]:
                v=matchnum(pat,line)
                if v is not None: req[k]=int(v)
    flags=[x for x in ['Fractured Item','Corrupted','Unidentified','Mirrored','Sanctified','Synthesised Item'] if re.search(r'^'+x+r'\s*$',raw,re.M|re.I)]
    return {'id':hashlib.sha256(raw.encode()).hexdigest()[:20],'raw':raw,'name':name,'base':base,'class':cls,'rarity':rarity,'slots':slots_for(cls),'properties':props,'stats':stats,'requirements':req,'modifiers':mods,'flags':flags}

def compare(item, profile):
    out=[]
    for slot in item['slots']:
        old=profile.get('equipped',{}).get(slot)
        equip=profile.get('equipped',{})
        if slot.startswith('Weapon'):
            suffix=slot.rsplit(' ',1)[1]
            partner=equip.get('Offhand '+suffix)
            # Dual-wield and two-handed swaps are different loadouts, not comparable single weapons.
            if two_handed(item['class']) and partner:
                current=' + '.join(x['name'] for x in (old,partner) if x)
                out.append({'slot':slot,'current':current,'delta':{},'note':'A two-handed weapon changes the entire set; single-weapon pDPS comparison is not valid. Offhand changes too.'})
                continue
            if old and two_handed(old.get('class','')) != two_handed(item['class']):
                out.append({'slot':slot,'current':old['name'],'delta':{},'note':'Different weapon setup; compare using the same skill and full set.'})
                continue
        elif slot.startswith('Offhand'):
            main=equip.get('Weapon '+slot.rsplit(' ',1)[1])
            if main and two_handed(main.get('class','')) and 'bow' not in main.get('class','').lower():
                out.append({'slot':slot,'current':main['name'],'delta':{},'note':'Verify offhand compatibility with the current two-handed weapon; not a direct equip recommendation.'})
                continue
        if not old: continue
        diffs={}
        for bucket in ['properties','stats']:
            for k,v in item[bucket].items():
                ov=old.get(bucket,{}).get(k)
                if isinstance(v,(int,float)) and isinstance(ov,(int,float)):
                    diffs[k]=round(v-ov,2)
            # Missing additive stats are zero only when both items identified.
            if bucket=='stats' and 'Unidentified' not in item['flags'] and 'Unidentified' not in old.get('flags',[]):
                for k in set(item[bucket])|set(old.get(bucket,{})):
                    diffs[k]=item[bucket].get(k,0)-old.get(bucket,{}).get(k,0)
        # Armour/evasion/ES are displayed defence properties, not hidden affixes.
        # When both items expose a defence value, absent other defence types are zero.
        defence=('armour','evasion','es')
        ip=item.get('properties',{}); op=old.get('properties',{})
        if any(k in ip for k in defence) and any(k in op for k in defence):
            for k in defence:
                if k in ip or k in op: diffs[k]=round(ip.get(k,0)-op.get(k,0),2)
        out.append({'slot':slot,'current':old['name'],'delta':diffs})
    return out

def local_verdict(item,profile):
    req=item['requirements']; char=profile.get('character',{})
    unmet=[f'{k}: required {v}, current {char[k]}' for k,v in req.items() if isinstance(char.get(k),int) and char[k]<v]
    missing=[k for k in req if not isinstance(char.get(k),int)]
    return {'comparisons':compare(item,profile),'unmet':unmet,'unknown_requirements':missing,'item':item}

def short_item(item):
    return {k:v for k,v in item.items() if k not in ['id','modifiers']}

def context(profile):
    return {'id':profile['id'],'name':profile['name'],'build_name':profile['build_name'],'stage':profile['stage'],'character':profile['character'],'skills':profile['skills'],'passives':profile['passives'],'notes':profile['notes'],'source_url':profile['url'],'guide':profile['guide'][:18000],'plan':profile.get('plan',{}),'skill_records':profile.get('skill_records',[]),'skill_setup':profile.get('skill_setup',[]),'vision_unknowns':profile.get('vision_unknowns',[]),'allocated_passives':profile.get('allocated_passives',[]),'equipped':{k:short_item(v) for k,v in profile['equipped'].items() if v}}

def cache_key(item, profiles, active, model):
    return hashlib.sha256(json.dumps([item['id'],[context(p) for p in profiles],active,model],sort_keys=True,ensure_ascii=False).encode()).hexdigest()

VERDICTS=['EQUIP','SELL','DISENCHANT','SALVAGE','CRAFT','KEEP','KEEP FOR ANOTHER BUILD','USE / UPGRADE','IDENTIFY','REVIEW','NEED INFO']
LEGACY_VERDICTS={'TAK':'EQUIP','KUŞAN':'EQUIP','SAKLA':'KEEP','TUT':'KEEP','DİĞER KARAKTER':'KEEP FOR ANOTHER BUILD','BAŞKA BUILD İÇİN TUT':'KEEP FOR ANOTHER BUILD','SAT / AT':'SELL','SELL / DISCARD':'SELL','SAT':'SELL','KULLAN / YÜKSELT':'USE / UPGRADE','İNCELE':'REVIEW','BİLGİ EKSİK':'NEED INFO'}
DISPOSAL={'SELL','DISENCHANT','SALVAGE'}
def override_decision(a,verdict,reason):
    # A guard changes the PRIMARY action, never leaves a conflicting AI summary as the instruction.
    a['ai_verdict']=a['verdict']; a['ai_summary']=a.get('summary','')
    a['ai_actions']=a.get('actions',[]); a['ai_alternative']=a.get('alternative','')
    a['verdict']=verdict; a['summary']=reason; a['condition']=''; a['alternative']=''; a['actions']=[reason]
    return a

def disposal_guard(a,item):
    if a['verdict'] not in DISPOSAL: return a
    flags=set(item.get('flags',[])); rarity=item.get('rarity')
    special=flags & {'Fractured Item','Mirrored','Sanctified','Synthesised Item'}
    if special:
        return override_decision(a,'REVIEW','Special feature: '+', '.join(sorted(special))+'. Check the special value of this item.')
    if rarity in {'Unique','Unknown'} or not item.get('slots'):
        return override_decision(a,'REVIEW','Verify unique/special value or item category.')
    # Ordinary magic bases can be judged before identification: limited affixes, known base/ilvl.
    # Rare items have more hidden affixes; explicitly request identification, not vague review.
    if 'Unidentified' in flags and rarity!='Magic':
        return override_decision(a,'IDENTIFY','Hidden modifiers could change the decision. Identify and copy again.')
    if a['verdict']=='SALVAGE' and not (item.get('properties',{}).get('quality',0)>0 or item.get('properties',{}).get('sockets')):
        return override_decision(a,'REVIEW','Quality or socket eligibility for salvage has not been verified.')
    if a['verdict']=='DISENCHANT' and 'Unidentified' in flags and not a.get('condition'):
        a['condition']='Identify first if required.'
    return a

def validate_analysis(a, profiles):
    if not isinstance(a,dict) or a.get('verdict') not in VERDICTS+list(LEGACY_VERDICTS) or not isinstance(a.get('summary'),str): raise ValueError('Gemini returned an invalid decision format.')
    original=a['verdict']; a['verdict']=LEGACY_VERDICTS.get(original,original)
    ids={p['id'] for p in profiles}
    a['summary']=a['summary'][:800]
    for k in ['pros','cons','unknowns','actions','blocking_unknowns']:
        if not isinstance(a.get(k),list): a[k]=[]
        a[k]=[str(x)[:400] for x in a[k][:8]]
    targets=a.get('targets',[])
    a['targets']=[{'profile_id':x['profile_id'],'slot':str(x.get('slot',''))[:100],'reason':str(x.get('reason',''))[:400]} for x in targets if isinstance(x,dict) and x.get('profile_id') in ids][:20] if isinstance(targets,list) else []
    if a.get('confidence') not in ['high','medium','low']: a['confidence']='low'
    for field in ('condition','alternative','future_build_id'):
        a[field]=str(a.get(field) or '')[:400]
    if a['verdict'] in DISPOSAL and (a['confidence']!='high' or a['blocking_unknowns'] or (original in ('SELL / DISCARD','SAT / AT') and a['unknowns'])):
        override_decision(a,'REVIEW','Decision-critical information is missing; verify before disposal.')
    if a['verdict']=='KEEP FOR ANOTHER BUILD' and not a['condition']:
        override_decision(a,'REVIEW','Clarify which build and item features justify keeping this item.')
    return a
