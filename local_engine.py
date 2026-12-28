"""Explainable, deliberately conservative offline loot and stash advice.

This is item-level evidence, not a build simulator or market-price engine.
It never recommends irreversible disposal from incomplete item data.
"""
from core import compare

STAT_LABELS = {
    'pdps':'physical DPS','edps':'elemental DPS','aps':'attacks/sec','crit':'critical chance',
    'life':'life','spirit':'spirit','str':'strength','dex':'dexterity','int':'intelligence',
    'fire':'fire resistance','cold':'cold resistance','lightning':'lightning resistance',
    'chaos':'chaos resistance','movement':'movement speed','armour':'armour','evasion':'evasion',
    'es':'energy shield','melee_levels':'melee skill levels','attack_levels':'attack skill levels',
    'spell_levels':'spell skill levels','all_skill_levels':'all skill levels'
}

def advice(item, profile, checks=None):
    """Produce a non-destructive recommendation from the recorded character snapshot."""
    char=profile.get('character',{})
    req=item.get('requirements',{})
    unmet=[k for k,v in req.items() if isinstance(char.get(k),int) and char[k]<v]
    unknown=[k for k in req if type(char.get(k)) is not int]
    comparisons=(checks or {}).get('comparisons')
    if comparisons is None: comparisons=compare(item,profile)
    def result(verdict, summary, slot=None, condition='', alternative='', pros=(), cons=()):
        return {'source':'local','verdict':verdict,'summary':summary,'condition':condition,
                'alternative':alternative,'pros':list(pros),'cons':list(cons),
                'unknowns':['Full build DPS, unparsed modifiers and trade value are not evaluated.'],
                'blocking_unknowns':[], 'targets':[{'profile_id':profile['id'],'slot':slot,'reason':summary}] if slot else []}
    if 'Unidentified' in item.get('flags',[]):
        return result('IDENTIFY','Hidden modifiers can change the decision. Identify and copy again.')
    if item.get('rarity')=='Unique' or set(item.get('flags',[])) & {'Fractured Item','Mirrored','Sanctified','Synthesised Item'}:
        return result('KEEP','Special item or modifier detected. Keep for a build or value check; no sale value is assumed.')
    if item.get('rarity') in {'Currency','Gem'} or 'gem' in item.get('class','').lower():
        return result('KEEP','Gem or currency detected. Record it in stash until its use is confirmed.')
    if unmet:
        return result('REQUIREMENTS NOT MET','Cannot equip with recorded stats: '+', '.join(f'{k} {char[k]}/{req[k]}' for k in unmet)+'.',condition='Recheck after closing the requirement gap.')
    if not item.get('slots'):
        return result('REVIEW','No supported equipment slot was found. Review the item manually.')
    records=[]
    for comp in comparisons:
        if comp.get('note'):continue
        delta={k:v for k,v in comp.get('delta',{}).items() if k in STAT_LABELS and isinstance(v,(int,float)) and v}
        wins={k:v for k,v in delta.items() if v>0}; losses={k:v for k,v in delta.items() if v<0}
        if not delta:continue
        # Count dimensions rather than inventing a universal DPS score.
        gap=sum(1 for k in wins if k in {'fire','cold','lightning','chaos'} and isinstance(char.get(k),int) and char[k]<75)
        records.append((comp,wins,losses,gap))
    def describe(values):
        return [f'{v:+g} {STAT_LABELS[k]}' for k,v in values.items()]
    clean=[r for r in records if r[1] and not r[2]]
    if clean:
        c,w,loss,gap=max(clean,key=lambda r:(r[3],len(r[1])))
        return result('UPGRADE CANDIDATE',
                      f"{c['slot']} vs {c['current']}: {', '.join(describe(w)[:3])}; no loss in measured dimensions.",
                      c['slot'],condition='Verify unparsed modifiers, actual skill scaling and requirements.'+(' Missing stats: '+', '.join(unknown) if unknown else ''),pros=describe(w))
    mixed=[r for r in records if r[1] and r[2]]
    if mixed:
        c,w,loss,gap=max(mixed,key=lambda r:(r[3],len(r[1]),-len(r[2])))
        return result('SIDEGRADE',f"{c['slot']}: {', '.join(describe(w)[:2])} gained; {', '.join(describe(loss)[:2])} lost.",c['slot'],condition='Choose based on the actual build. Not a full DPS or survival calculation.',pros=describe(w),cons=describe(loss))
    empty=[slot for slot in item['slots'] if slot not in profile.get('equipped',{}) and not slot.startswith(('Weapon','Offhand'))]
    if empty:
        return result('CHECK EMPTY SLOT',f"No equipment is recorded for {empty[0]}. Check what is actually equipped before deciding.",empty[0])
    if records and all(r[2] and not r[1] for r in records):
        c,w,loss,gap=records[0]
        return result('SKIP FOR THIS CHARACTER',f"No measured improvement in comparable recorded slots; {c['slot']} loses {', '.join(describe(loss)[:2])}.",c['slot'],condition='Check other characters, unparsed modifiers and trade value before disposal.',cons=describe(loss))
    return result('REVIEW','There is not enough comparable equipment data for a reliable upgrade recommendation.',condition='Record equipped gear and actual stats first.')

def stash_candidates(rows,profile,limit=12):
    results=[]
    for row in rows:
        item=row.get('item')
        if not isinstance(item,dict) or not item.get('slots') or not row.get('tag'):continue
        a=advice(item,profile)
        if a['verdict'] in ('UPGRADE CANDIDATE','SIDEGRADE','CHECK EMPTY SLOT'):
            results.append({'tag':row['tag'],'name':item['name'],'location':row.get('location','Stash'),'advice':a})
    rank={'UPGRADE CANDIDATE':0,'SIDEGRADE':1,'CHECK EMPTY SLOT':2}
    return sorted(results,key=lambda x:rank[x['advice']['verdict']])[:limit]
