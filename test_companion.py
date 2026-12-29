import json, os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from core import disposal_guard, parse_item, compare, validate_analysis, is_poe_item
tmp=tempfile.TemporaryDirectory()
os.environ['FLYZ_POE_DATA']=tmp.name
import app
SAMPLE="""Item Class: Two Hand Swords
Rarity: Rare
Fixture Drop
Flourished Longsword
--------
Quality: +20% (augmented)
Physical Damage: 91-119 (augmented)
Critical Hit Chance: 5.00%
Attacks per Second: 1.20
--------
Requires: Level 33, 39 Str, 29 Dex
--------
Item Level: 33
--------
Grants Skill: Parry
--------
{ Fractured Prefix Modifier "Serrated" (Tier: 7) — Damage, Physical, Attack }
64(50-64)% increased Physical Damage
{ Prefix Modifier "Infusing" (Tier: 5) — Damage, Elemental, Fire, Cold, Lightning }
70(48-71)% increased Elemental Damage with Attacks
{ Suffix Modifier "of Ire" (Tier: 6) — Damage, Attack, Critical }
+11(10-11)% to Critical Damage Bonus
{ Suffix Modifier "of Conquest" (Tier: 5) — Life }
Gain 25(19-28) Life per enemy killed
{ Suffix Modifier "of the Wrestler" (Tier: 7) — Attribute }
+10(9-12) to Strength
--------
Fractured Item"""
class TestCompanion(unittest.TestCase):
    def setUp(self):
        old=json.loads((Path(__file__).parent/'tests'/'fixture_profile.json').read_text())
        p=app.migrate(old)[0]
        app.DB={'schema':1,'profiles':{p['id']:p},'active':p['id'],'history':[],'stash':[],'model':'gemini-test','catalog':{}}
        self.p=p; app.KEY='fake-test-not-real'; app.ensure_tags()
    def test_synthetic_migration_and_dps(self):
        self.assertEqual(len(self.p['equipped']),9)
        self.assertEqual(self.p['equipped']['Weapon 1']['properties']['pdps'],120.0)
        self.assertEqual(self.p['equipped']['Weapon 1']['stats']['melee_levels'],3)
        self.assertEqual(self.p['equipped']['Body Armour']['stats']['life'],60)
        self.assertEqual(self.p['equipped']['Amulet']['stats']['str'],8)
        self.assertNotIn('movement',self.p['equipped']['Boots']['stats'])
    def test_drop_parse(self):
        item=parse_item(SAMPLE)
        self.assertEqual(item['properties']['pdps'],126.0)
        self.assertEqual(item['requirements'],{'level':33,'str':39,'dex':29})
        self.assertEqual(item['modifiers'][0]['tier'],7)
        self.assertEqual(item['stats']['str'],10)
        self.assertEqual(item['flags'],['Fractured Item'])
        d=compare(item,self.p)[0]['delta']; self.assertEqual(d['pdps'],6.0); self.assertEqual(d['melee_levels'],-3)
    def test_ring_two_slots(self):
        item=self.p['equipped']['Ring 1']
        self.assertEqual(len(compare(item,self.p)),2)
    def test_confirmed_equip_and_stash(self):
        id=app.make_record(SAMPLE)
        with self.assertRaises(ValueError): app.post('/api/equip',{'id':id,'profile_id':self.p['id'],'slot':'Weapon 1'})
        app.post('/api/stash',{'id':id,'profile_id':self.p['id']})
        app.post('/api/stash',{'id':id,'profile_id':self.p['id']})
        self.assertEqual(len(app.DB['stash']),1)
        app.post('/api/equip',{'id':id,'profile_id':self.p['id'],'slot':'Weapon 1','confirm':True})
        self.assertEqual(self.p['equipped']['Weapon 1']['name'],'Fixture Drop')
    def test_ai_guard_and_multichar_context(self):
        other=app.profile('Alt'); app.DB['profiles'][other['id']]=other
        rid=app.make_record(SAMPLE); rec=app.find_record(rid)
        with patch('app.complete',return_value={'verdict':'SELL / DISCARD','summary':'discard','confidence':'high','unknowns':[]}) as fake:
            app.analysis_job(rid,rec,[self.p,other],'gemini-test')
            self.assertIn(other['id'],fake.call_args.args[0])
        self.assertEqual(rec['analysis']['verdict'],'REVIEW')
    def test_disposal_nonblocking_unknowns(self):
        for verdict in ['SELL','DISENCHANT','SALVAGE']:
            a=validate_analysis({'verdict':verdict,'summary':'Weak item.','confidence':'high','unknowns':['Trade price unknown'],'blocking_unknowns':[]},[self.p])
            self.assertEqual(a['verdict'],verdict)
        a=validate_analysis({'verdict':'SELL','summary':'Weak item.','confidence':'high','blocking_unknowns':['Other character potential uncertain']},[self.p])
        self.assertEqual(a['verdict'],'REVIEW')
    def test_unidentified_magic_disposal_and_defences(self):
        item=parse_item("Item Class: Body Armours\nRarity: Magic\nMail Vestments\n--------\nArmour: 83\nEnergy Shield: 30\n--------\nRequires: 17 Strength, 17 Int\n--------\nItem Level: 32\n--------\nUnidentified")
        self.p['equipped']['Body Armour']={'name':'Fixture Armour','class':'Body Armours','properties':{'evasion':237,'ilvl':38},'stats':{'life':58},'flags':[]}
        diff=compare(item,self.p)[0]['delta']
        self.assertEqual(diff,{'armour':83,'es':30,'evasion':-237,'ilvl':-6})
        a=validate_analysis({'verdict':'SELL','summary':'Weak magic base; sell.','confidence':'high','unknowns':['Hidden magic modifiers unknown.'],'blocking_unknowns':[]},[self.p])
        self.assertEqual(disposal_guard(a,item)['verdict'],'SELL')
        rare={**item,'rarity':'Rare'}
        a=validate_analysis({'verdict':'SELL','summary':'Sell.','confidence':'high'},[self.p])
        a=disposal_guard(a,rare)
        self.assertEqual(a['verdict'],'IDENTIFY')
        self.assertNotEqual(a['summary'],a['ai_summary'])
        special={**item,'flags':['Unidentified','Fractured Item']}
        a=validate_analysis({'verdict':'SELL','summary':'Sell.','confidence':'high'},[self.p])
        self.assertEqual(disposal_guard(a,special)['verdict'],'REVIEW')
    def test_corrupted_is_not_blanket_blocker(self):
        item={**parse_item(SAMPLE),'flags':['Corrupted']}
        a=validate_analysis({'verdict':'SELL','summary':'Weak item.','confidence':'high'},[self.p])
        self.assertEqual(disposal_guard(a,item)['verdict'],'SELL')
    def test_two_hand_swap_is_not_single_weapon_delta(self):
        item=parse_item(SAMPLE)
        old=dict(item, name='One hand', **{'class':'One Hand Swords'})
        self.p['equipped']['Weapon 2']=old;self.p['equipped']['Offhand 2']=old
        comp=next(c for c in compare(item,self.p) if c['slot']=='Weapon 2')
        self.assertEqual(comp['delta'],{})
        self.assertIn('Offhand',comp['note'])
    def test_future_build_requires_condition(self):
        a=validate_analysis({'verdict':'KEEP FOR ANOTHER BUILD','summary':'Keep','confidence':'high'},[self.p])
        self.assertEqual(a['verdict'],'REVIEW')
        a=validate_analysis({'verdict':'KEEP FOR ANOTHER BUILD','summary':'Keep','confidence':'high','condition':'If starting a Druid, for physical skill levels.'},[self.p])
        self.assertEqual(a['verdict'],'KEEP FOR ANOTHER BUILD')
    def test_meta_library_coverage(self):
        self.assertEqual(len({b['class'] for b in app.META_BUILDS['builds']}),10)
        self.assertEqual(len({b['id'] for b in app.META_BUILDS['builds']}),len(app.META_BUILDS['builds']))
    def test_ai_bad_response(self):
        with self.assertRaises(ValueError): validate_analysis({'verdict':'???'},[self.p])
    def test_invalid_clipboard(self):
        with self.assertRaises(ValueError): parse_item('secret text')
    def test_secret_not_in_state(self):
        self.assertNotIn(app.KEY,json.dumps(app.response_state()))
    def test_catalog_search_mock(self):
        with patch('app.cat_load',return_value={'A':{'name':'Example Skill'},'B':{'name':'Test'}}):
            self.assertEqual(app.cat_search('Example','gems')[0]['id'],'A')
    def test_partial_vision_and_ambiguous_skill(self):
        catalog={'active':[{'id':'slash1','name':'Sword Slash'},{'id':'slash2','name':'Sword Slash'},{'id':'sand','name':'Sand of the Dunes'},{'id':'blood','name':'Bloodied Blade'},{'id':'charged','name':'Charged Slash'}],'support':[],'passive':[]}
        candidates=[{'name':'Sword Slash','level':14,'weapon_set':'I'},{'name':'Sword Slash','level':14,'weapon_set':'II','supports':[]},{'name':'Sand of the Dunes','level':11,'weapon_set':'I'},{'name':'Bloodied Blade','level':13,'weapon_set':'I'},{'name':'Charged Slash','level':13,'weapon_set':'I'}]
        data={'profile_id':self.p['id'],'skill_candidates':candidates,'skills':'Sword Slash (Level 14, I, DPS: 1.251) - 2 support sockets filled, names unreadable','unknowns':['Skill quality not visible']}
        self.p['character']={'level':41,'fire':16}
        with patch('app.picker_data',return_value=catalog):
            r=app.post('/api/vision/apply',data)
            self.assertEqual(r['added'],5); self.assertEqual(len(r['skill_setup']),5)
            self.assertEqual([x['weapon_set'] for x in r['skill_setup']],['1','2','1','1','1'])
            self.assertTrue(all(x['quality'] is None for x in r['skill_setup']))
            self.assertFalse(r['skill_setup'][0]['supports_known']); self.assertTrue(r['skill_setup'][1]['supports_known'])
            self.assertEqual(r['skill_setup'][0]['catalog_status'],'unresolved')
            self.assertEqual(len(r['skill_setup'][0]['catalog_candidates']),2)
            self.assertIn('DPS: 1.251',r['skill_setup'][0]['observed_summary'])
            self.assertEqual(r['skill_setup'][2]['id'],'sand')
            r=app.post('/api/vision/apply',data); self.assertEqual(r['added'],0);self.assertEqual(r['updated'],5)
            app.post('/api/profile/update',{'skill_setup':r['skill_setup']})
            self.assertEqual(len(self.p['skill_setup']),5);self.assertIsNone(self.p['skill_setup'][0]['quality'])
            self.assertEqual(self.p['character'],{'level':41,'fire':16})
    def test_clipboard_format_guard(self):
        self.assertTrue(is_poe_item(SAMPLE))
        for raw in ['random copied secret','Item Class: random secret','Item Class: Sword\nRarity: Fake\nSecret\n--------','Item Class: Sword\nRarity: Rare\nSecret']:
            self.assertFalse(is_poe_item(raw))
    def test_scan_review_and_snapshot(self):
        app.post('/api/scan/start',{'mode':'gear'})
        self.assertTrue(app.scan_capture(SAMPLE))
        scan=app.DB['scan']; rid=scan['rows'][0]['id']
        self.assertEqual(len(app.DB['history']),0)
        app.post('/api/scan/finish',{'ai':False})
        with self.assertRaises(ValueError): app.post('/api/scan/commit',{'scan_id':scan['id'],'selected':[rid],'slots':{rid:'Helmet'}})
        app.post('/api/scan/commit',{'scan_id':scan['id'],'selected':[rid],'slots':{rid:'Weapon 1'}})
        self.assertEqual(self.p['equipped']['Weapon 1']['name'],'Fixture Drop')
        self.assertFalse(app.scan_capture(SAMPLE))
        app.post('/api/scan/start',{'mode':'stash','label':'Currency'})
        currency='Item Class: Stackable Currency\nRarity: Currency\nExalted Orb\n--------\nStack Size: 12/20\n--------'
        app.scan_capture(currency); scan=app.DB['scan']
        app.post('/api/scan/finish',{'ai':False})
        app.post('/api/scan/commit',{'scan_id':scan['id'],'selected':[scan['rows'][0]['id']]})
        self.assertEqual(app.DB['inventory']['currency']['rows'][0]['quantity'],12)
    def test_batch_single_call_and_media_unknown(self):
        app.post('/api/scan/start',{'mode':'stash','label':'Gems'})
        with patch('app.complete',return_value={'entries':[{'name':'Uncut Skill Gem','category':'Skill Gem','quantity':None,'level':12}]}):
            app.post('/api/scan/media',{'mime':'image/png','data':'YQ=='})
        scan=app.DB['scan']; row=scan['rows'][0]
        self.assertIsNone(row['quantity'])
        with patch('app.complete',return_value={'advice':[{'id':row['id'],'text':'Keep'}]}) as f:
            app.scan_job(scan['id'],scan['rows'],[self.p],'gemini-test')
            self.assertEqual(f.call_count,1)
        self.assertEqual(scan['rows'][0]['advice'],'Keep')
    def test_progress_and_general_chat(self):
        app.post('/api/progress/level',{'profile_id':self.p['id'],'level':42})
        self.assertEqual(self.p['character']['level'],42)
        with patch('app.complete',return_value={'answer':'Reply','scope':'general'}) as f:
            app.post('/api/chat',{'scope':'general','question':'What is armour?'})
            self.assertNotIn(self.p['id'],f.call_args.args[0])
        self.assertEqual(len(self.p['chat']),1)
        self.assertEqual(self.p['chat'][0]['model'],app.DB['model'])
        with patch('app.complete',return_value={'answer':'Reply','scope':'character'}) as f:
            app.post('/api/chat',{'scope':'character','question':'My build?'})
            self.assertIn(self.p['id'],f.call_args.args[0])
    def test_warning_item_name(self):
        raw='Item Class: One Hand Swords\nRarity: Rare\nYou cannot use this item. Its stats will be ignored\n--------\nFixture Warning Sword\nTreasured Blade\n--------\nPhysical Damage: 33-47 (augmented)\nAttacks per Second: 1.52 (augmented)\n--------\nRequires: Level 37, 32 Str, 44 Dex'
        item=parse_item(raw)
        self.assertEqual(item['name'],'Fixture Warning Sword')
        self.assertEqual(item['base'],'Treasured Blade')
        self.assertEqual(item['raw'],raw)
    def test_gear_review_validates_slots_and_preserves_gear(self):
        self.p['character']['level']=41
        before=json.dumps(self.p['equipped'],sort_keys=True)
        with patch('app.complete',return_value={'summary':'test','slots':[{'slot':'Weapon 1','priority':'upgrade','reason':'test','target':'sword'},{'slot':'invented','priority':'urgent'},{'slot':'Boots','priority':'invalid'}]}) as call:
            r=app.post('/api/gear/review',{})
            self.assertEqual(call.call_count,1)
        self.assertEqual(set(r['slots']),{'Weapon 1','Boots'})
        self.assertEqual(r['slots']['Boots']['priority'],'unknown')
        self.assertEqual(r['slots']['Weapon 1']['item_id'],self.p['equipped']['Weapon 1']['id'])
        self.assertEqual(r['level'],41)
        self.assertEqual(r['model'],app.DB['model'])
        self.assertEqual(json.dumps(self.p['equipped'],sort_keys=True),before)
    def test_tags_unique_and_persistent(self):
        app.post('/api/scan/start',{'mode':'stash','label':'Gems'})
        self.assertTrue(app.scan_capture(SAMPLE));self.assertTrue(app.scan_capture(SAMPLE))
        scan=app.DB['scan'];app.post('/api/scan/finish',{'ai':False})
        app.post('/api/scan/commit',{'scan_id':scan['id'],'selected':[r['id'] for r in scan['rows']]})
        rows=app.DB['inventory']['gems']['rows'];first,second=[r['tag'] for r in rows]
        self.assertNotEqual(first,second)
        app.post('/api/inventory/remove-row',{'key':'gems','row_id':rows[0]['id']})
        self.assertIsNone(app.tag_lookup(first));self.assertIsNotNone(app.tag_lookup(second))
        app.ensure_tags();self.assertEqual(app.DB['inventory']['gems']['rows'][0]['tag'],second)
    def test_chat_actions_exact_tag_and_confirm(self):
        rid=app.make_record(SAMPLE);rec=app.find_record(rid);tag=rec['tag']
        with patch('app.complete',return_value={'answer':f'Fixture Drop #{tag}','scope':'character','actions':[{'kind':'equip','tag':tag,'slot':'Weapon 1'},{'kind':'equip','tag':99999,'slot':'Weapon 1'},{'kind':'arbitrary_file'}]}) as f:
            msg=app.post('/api/chat',{'scope':'character','question':'Save'})
            self.assertIn('"tag": '+str(tag),f.call_args.args[0]);self.assertEqual(len(msg['actions']),1)
        a=msg['actions'][0]
        with self.assertRaises(ValueError): app.post('/api/chat/apply',{'profile_id':self.p['id'],'message_id':msg['id'],'action_id':a['id']})
        app.post('/api/chat/apply',{'profile_id':self.p['id'],'message_id':msg['id'],'action_id':a['id'],'confirm':True})
        self.assertEqual(self.p['equipped']['Weapon 1']['name'],'Fixture Drop')
        self.assertEqual(a['status'],'applied')
        with self.assertRaises(ValueError): app.post('/api/chat/apply',{'profile_id':self.p['id'],'message_id':msg['id'],'action_id':a['id'],'confirm':True})
    def test_chat_memory_long_history_stats_and_image(self):
        self.p['chat']=[{'question':'Old decision '+str(i),'answer':'Remember '+str(i),'scope':'character','time':str(i).zfill(3)} for i in range(75)]
        question=('INT is now 24. '+'long text '*1000).strip()
        image={'mime':'image/png','data':'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aXz0AAAAASUVORK5CYII='}
        def fake(prompt,model,im,effort=None):
            self.assertEqual(im,image)
            self.assertIn('Old decision 0',prompt)
            self.assertIn(question,prompt)
            self.assertEqual(self.p['chat'][-1]['status'],'pending')
            return {'answer':'x'*14000,'scope':'character','memory_updates':[{'quote':'INT is now 24.'},{'quote':'invented'}],'actions':[{'kind':'set_stats','stats':{'int':24,'fire':75}},{'kind':'set_stats','stats':{'unknown':99}},{'kind':'set_stage','stage':'Act 4'}]}
        with patch('app.complete',side_effect=fake):
            m=app.post('/api/chat',{'question':question,'image':image,'scope':'character'})
        self.assertEqual(len(self.p['chat']),76)
        self.assertEqual(m['question'],question);self.assertEqual(len(m['answer']),14000)
        self.assertEqual(m['status'],'done');self.assertEqual(len(m['actions']),2)
        self.assertEqual(self.p['chat_memory'][0]['text'],'INT is now 24.')
        self.assertEqual(len(self.p['chat_memory']),1)
        self.assertTrue((app.DATA/'chat_media'/m['attachment']['name']).exists())
        a=m['actions'][0]
        app.post('/api/chat/apply',{'profile_id':self.p['id'],'message_id':m['id'],'action_id':a['id'],'confirm':True})
        self.assertEqual(self.p['character']['int'],24);self.assertEqual(self.p['character']['fire'],75)
        with self.assertRaises(ValueError):app.post('/api/chat',{'question':'x'*120001})
        app.post('/api/chat/memory',{'profile_id':self.p['id'],'note':'Budget 100 chaos'})
        self.assertEqual(self.p['chat_memory_note'],'Budget 100 chaos')
    def test_chat_failure_retained_and_general_scope(self):
        self.p['chat']=[{'question':'private build secret','answer':'private','scope':'character'}]
        with patch('app.complete',side_effect=ValueError('rate limit')) as f:
            with self.assertRaises(ValueError):app.post('/api/chat',{'question':'General question','scope':'general'})
            self.assertNotIn('private build secret',f.call_args.args[0])
        self.assertEqual(self.p['chat'][-1]['status'],'failed')
        self.assertEqual(self.p['chat'][-1]['question'],'General question')
    def test_compaction_preserves_archive_and_recalls(self):
        self.p['chat']=[{'question':f'Old decision {i} '+('Fixture Future Boots' if i==0 else ''),'answer':'a'*2000,'scope':'character','time':str(i).zfill(3)} for i in range(42)]
        self.p['chat'].append({'question':'General information','answer':'a','scope':'general'})
        before=json.dumps(self.p['chat'])
        plan=app.compaction_plan(self.p,'character');self.assertEqual(len(plan['turns']),34)
        self.assertFalse(app.compact_save(self.p,plan,{'compaction':{'entries':[{'kind':'goal','text':'invalid','refs':['999']} ]}}))
        result={'compaction':{'entries':[{'kind':'purchase','text':'Fixture Future Boots purchased for later.','refs':['1']}]}}
        self.assertTrue(app.compact_save(self.p,plan,result))
        self.assertEqual(json.dumps(self.p['chat']),before)
        digest=self.p['chat_digest'];self.assertEqual(len(digest['covered']),34)
        self.assertLess(digest['digest_chars'],digest['raw_chars'])
        self.assertIsNone(app.compaction_plan(self.p,'character'))
        recall=app.chat_context(self.p,'Fixture Future Boots','character')
        self.assertIn('1',[x['ref'] for x in recall['history']])
        self.assertLess(len(recall['history']),20)
        self.assertNotIn('Fixture Future Boots',str(app.chat_context(self.p,'General information','general')))
        with patch('app.complete',return_value={'answer':'test','scope':'character'}) as f:
            app.post('/api/chat',{'question':'Fixture Future Boots what was it?','scope':'character'})
            self.assertEqual(f.call_count,1)
            self.assertIn('compacted_memory',f.call_args.args[0])
        self.assertEqual(len(self.p['chat']),44)
    def test_local_engine_without_key(self):
        app.KEY=''
        self.p['character'].update(level=60,str=100,dex=100)
        raw="Item Class: Two Hand Swords\nRarity: Rare\nSynthetic upgrade\nExample Longsword\n--------\nPhysical Damage: 110-130\nAttacks per Second: 1.20\n+3 to Level of all Melee Skills\n--------\nItem Level: 40"
        with patch('app.complete') as fake:
            rid=app.make_record(raw,auto=True)
            rec=app.find_record(rid)
            self.assertIsNone(rec['analysis'])
            self.assertEqual(rec['local']['advice']['verdict'],'UPGRADE CANDIDATE')
            self.assertEqual(rec['local']['advice']['targets'][0]['slot'],'Weapon 1')
            app.post('/api/stash',{'id':rid,'profile_id':self.p['id']})
            hits=app.post('/api/local/stash-review',{})['results']
            self.assertEqual(hits[0]['name'],'Synthetic upgrade')
            self.assertEqual(hits[0]['advice']['source'],'local')
            app.post('/api/local/recheck',{'id':rid})
            fake.assert_not_called()
    def test_offline_rules_do_not_overstate(self):
        from local_engine import advice
        raw="Item Class: Rings\nRarity: Rare\nSynthetic ring\nExample Ring\n--------\nRequires: Level 60\n--------\n+20% to Fire Resistance"
        self.p['character']['level']=10
        self.assertEqual(advice(parse_item(raw),self.p)['verdict'],'REQUIREMENTS NOT MET')
        self.assertEqual(advice(parse_item(raw+'\n--------\nUnidentified'),self.p)['verdict'],'IDENTIFY')
        self.assertEqual(advice(parse_item(raw+'\n--------\nFractured Item'),self.p)['verdict'],'KEEP')
        self.p['character']['level']=70
        result=advice(parse_item(raw),self.p)
        self.assertEqual(result['source'],'local')
        self.assertNotIn(result['verdict'],('SELL','DISENCHANT','SALVAGE','EQUIP'))
    def test_provider_switch_and_chatgpt_routing(self):
        account='a'*32
        with patch.object(app.CHATGPT,'connected',return_value=True),patch.object(app.CHATGPT,'models',return_value=[{'slug':'gpt-test','name':'GPT Test'}]),patch.object(app.CHATGPT,'complete',return_value={'ok':True}) as mock:
            app.RT['auto']=True
            app.post('/api/ai/provider',{'provider':'chatgpt','account':account})
            self.assertFalse(app.RT['auto'])
            result=app.post('/api/models',{})
            model='chatgpt:'+account+':gpt-test'
            self.assertEqual(result['models'],[model]);self.assertEqual(app.DB['model'],model)
            self.assertEqual(app.complete('test',model),{'ok':True})
            mock.assert_called_once_with(account,'gpt-test','test',None)
            with self.assertRaises(ValueError):app.post('/api/settings',{'model':'gemini-other'})
            app.post('/api/ai/provider',{'provider':'local'})
            self.assertFalse(app.ai_ready());self.assertEqual(app.DB['model'],'')
            app.post('/api/ai/provider',{'provider':'gemini'})
            self.assertEqual(app.DB['model'],'gemini-test')
    def test_effort_routing_and_independent_chat_model(self):
        model='gemini-helium';other='gemini-4-carbon'
        app.DB['model']=model;app.RT['models']=[model,other]
        response={'candidates':[{'content':{'parts':[{'text':'{}'}]}}]}
        with patch('app.gemini_request',return_value=response) as call:
            app.complete('loot',model)
            self.assertEqual(call.call_args.args[1]['generationConfig']['thinkingConfig'],{'thinkingLevel':'LOW'})
            app.complete('guide',model,effort='high')
            self.assertEqual(call.call_args.args[1]['generationConfig']['thinkingConfig'],{'thinkingLevel':'HIGH'})
            app.complete('older','gemini-2.5-pro',effort='medium')
            self.assertEqual(call.call_args.args[1]['generationConfig']['thinkingConfig'],{'thinkingBudget':4096})
            app.complete('unknown','gemini-test')
            self.assertNotIn('thinkingConfig',call.call_args.args[1]['generationConfig'])
        with patch('app.complete',return_value={'answer':'OK','scope':'general'}) as call:
            result=app.post('/api/chat',{'question':'test','scope':'general','model':other})
            self.assertEqual(call.call_args.kwargs['effort'],'medium')
            self.assertEqual(result['model'],other);self.assertEqual(result['effort'],'medium')
            self.assertEqual(app.DB['model'],model)
            with self.assertRaises(ValueError):app.post('/api/chat',{'question':'test','model':'gemini-unlisted'})
            with self.assertRaises(ValueError):app.post('/api/chat',{'question':'test','effort':'invalid'})
        self.assertEqual(app.resolve_effort('gemini-3-pro-preview','medium'),'low')
        self.assertEqual(app.resolve_effort('gemini-test','medium'),'auto')
        with patch('app.complete',return_value={'summary':'plan'}) as call:
            self.p['notes']='guide target'
            app.post('/api/plan',{})
            self.assertEqual(call.call_args.kwargs['effort'],'high')
        self.assertEqual(app.response_state()['effort_options'][model],['minimal','low','medium','high','xhigh'])
    def test_chatgpt_low_and_medium_effort(self):
        account='a'*32;model='chatgpt:'+account+':gpt-6.2-sol'
        with patch.object(app.CHATGPT,'complete',return_value={'ok':True}) as mock:
            app.complete('loot',model)
            mock.assert_called_with(account,'gpt-6.2-sol','loot',None,effort='low')
            app.complete('chat',model,effort='medium')
            mock.assert_called_with(account,'gpt-6.2-sol','chat',None,effort='medium')
    def test_multi_image_chat_and_cleanup(self):
        image={'mime':'image/png','data':'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aXz0AAAAASUVORK5CYII='}
        second=dict(image);images=[image,second]
        with patch('app.complete',return_value={'answer':'Both images','scope':'general'}) as call:
            result=app.post('/api/chat',{'question':'compare','images':images,'scope':'general'})
            self.assertEqual(call.call_count,1);self.assertEqual(call.call_args.args[2],images)
            self.assertEqual(len(result['attachments']),2)
            self.assertEqual(len({x['name'] for x in result['attachments']}),2)
            files=[app.DATA/'chat_media'/a['name'] for a in result['attachments']]
            self.assertTrue(all(f.exists() for f in files))
        self.assertEqual(len(app.message_attachments({'attachment':result['attachments'][0]})),1)
        app.post('/api/chat/clear',{})
        self.assertTrue(all(not f.exists() for f in files))
        self.assertEqual(self.p['chat'],[])
    def test_multi_vision_and_batch_image_limits(self):
        image={'mime':'image/png','data':'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aXz0AAAAASUVORK5CYII='}
        before=dict(self.p['character'])
        with patch('app.complete',return_value={'character':{'level':42}}) as call:
            self.assertEqual(app.post('/api/vision',{'images':[image,image]}),{'character':{'level':42}})
            self.assertEqual(call.call_count,1);self.assertEqual(call.call_args.args[2],[image,image])
            self.assertEqual(self.p['character'],before)
            with self.assertRaises(ValueError):app.post('/api/vision',{'images':[image]*11})
            with self.assertRaises(ValueError):app.post('/api/vision',{'images':[image,{'mime':'image/png','data':'AAAA'}]})
            with self.assertRaises(ValueError):app.post('/api/vision',{'images':[]})
            with patch.object(app,'MAX_IMAGE_TOTAL',100):
                with self.assertRaises(ValueError):app.post('/api/vision',{'images':[image,image]})
            self.assertEqual(call.call_count,1)
            app.post('/api/vision',image)
            self.assertEqual(call.call_args.args[2],[image])
        with patch('app.gemini_request',return_value={'candidates':[{'content':{'parts':[{'text':'{}'}]}}]}) as call:
            app.complete('compare','gemini-helium',[image,image])
            self.assertEqual(len(call.call_args.args[1]['contents'][0]['parts']),3)
    def test_inline_reply_batch_and_memory(self):
        self.p['chat']=[
          {'id':'source-a','question':'build','answer':'**First recommendation**: use sword.','scope':'character','status':'done'},
          {'id':'source-b','question':'gear','answer':'Second recommendation: get life.','scope':'character','status':'done'}]
        replies=[
          {'source_ref':1,'source_id':'source-a','quote':'First recommendation','reply':'Sword already equipped.'},
          {'source_ref':1,'source_id':'source-a','quote':'use sword','reply':'What about my other weapon?'},
          {'source_ref':2,'source_id':'source-b','quote':'Second recommendation','reply':'My life is 1163.'},
          {'source_ref':2,'source_id':'source-b','quote':'get life','reply':'Which ring should I replace?'}]
        with patch('app.complete',return_value={'answer':'Four answers','scope':'character','memory_updates':[{'quote':'Sword already equipped.'},{'quote':'First recommendation'}]}) as call:
            result=app.post('/api/chat',{'question':'','scope':'character','replies':replies})
            self.assertEqual(call.call_count,1)
            self.assertEqual(result['replies'],replies)
            payload=json.loads(call.call_args.args[0][call.call_args.args[0].index('{"scope":'):])
            self.assertEqual(payload['inline_replies'],replies);self.assertEqual(payload['question'],'')
            self.assertEqual(app.chat_pack(('3',result))['replies'],replies)
            self.assertEqual([m['text'] for m in self.p['chat_memory']],['Sword already equipped.'])
        with patch('app.complete',return_value={'answer':'ok','scope':'general'}) as call:
            app.post('/api/chat',{'question':'One more thing','scope':'general','replies':replies})
            self.assertEqual(call.call_count,1)
    def test_inline_reply_validation_and_legacy_source(self):
        self.p['chat']=[{'answer':'Older answer','question':'before','scope':'character'}]
        row={'source_ref':1,'source_id':'','quote':'Older answer','reply':'my reply'}
        with patch('app.complete',return_value={'answer':'ok','scope':'character'}) as call:
            for bad in [{**row,'source_ref':2},{**row,'source_id':'wrong'},{**row,'reply':'   '},{**row,'quote':'x'*6001}]:
                with self.assertRaises(ValueError):app.post('/api/chat',{'replies':[bad]})
            with self.assertRaises(ValueError):app.post('/api/chat',{'replies':[row]*13})
            self.assertEqual(call.call_count,0)
            reply={**row,'reply':'x'*12000}
            with self.assertRaises(ValueError):app.post('/api/chat',{'question':'x'*115000,'replies':[reply]})
            result=app.post('/api/chat',{'replies':[row]})
            self.assertEqual(result['replies'],[row])
            self.assertEqual(call.call_count,1)
    def test_chat_trade_format_guidance(self):
        with patch('app.complete',return_value={'answer':'ok','scope':'character'}) as call:
            app.post('/api/chat',{'question':'Trade filter for belts','scope':'character'})
            prompt=call.call_args.args[0]
            self.assertIn('Filter | Min | Max | Note',prompt)
            self.assertIn('do not invent numbers',prompt)
    def test_guide_host_guard(self):
        with self.assertRaises(ValueError): app.fetch_guide('https://127.0.0.1/poe-2/')
if __name__=='__main__': unittest.main()
