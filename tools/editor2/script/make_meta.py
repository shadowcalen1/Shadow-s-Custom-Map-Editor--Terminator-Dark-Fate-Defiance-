"""make_meta.py - writes tools/data/script_meta.json, the script editor's own metadata for the game's actions and conditions
(📄5.2j §2; facts 📄2j). Edit the tables here, then: python -m script.make_meta

Per entry: title (short, English), category, and where they apply: latent (takes time), kind (conditions: state or event),
not (how NOT is written: param, flip or refuse), hidden (structural: drawn as wires and nodes), twin (a network action's
single-player twin, for the For player field), midchain (how a Branch tests it, 📄5.2h §5), and per parameter: subtype
(for [text]), by (its real type follows an earlier select: {"select": index, "types": {choice: type}}), pair (unit and group
fields that may both be set). Measured things (modes, untested, campaign only, variable slots) come from the stock scripts
in catalogue.py, not from here."""
import os, json
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, '..', '..', 'data', 'script_meta.json')

U, MV, RF, FL, VA, MS, CA, ZM, END, NET, GM, HID = ('Units', 'Movement', 'Reinforcements', 'Flow and timing', 'Variables', 'Messages and objectives',
                                                   'Camera and cut-scenes', 'Zones and map', 'Mission end', 'Network', 'Global map', 'Hidden')
# sysname: (title, category, flags)   flags: L latent, E event (conditions), H hidden (structural)
T = {
 'a_waitTime': ('Wait', FL, 'L'), 'a_label': ('Label', HID, 'H'), 'a_gotoLabel': ('Go to label', HID, 'H'), 'a_gotoIf': ('If (expression)', HID, 'H'),
 'a_gotoIfObjectIn': ('If object in zone or building', HID, 'H'), 'a_gotoIfObjectAlive': ('If object alive', HID, 'H'),
 'a_switchTriggerState': ('Switch trigger on or off', HID, 'H'), 'a_endTrigger': ('End', HID, 'H'), 'a_restartTrigger': ('Restart this trigger', FL, ''),
 'a_spawnUnitGroupToZone': ('Spawn unit', U, ''), 'a_moveUnits': ('Move units', MV, ''), 'a_sitDownInBuildingOrTransport': ('Enter building or vehicle', MV, ''),
 'a_changeTeamForUnits': ('Change team', U, ''), 'a_setUnitPatrolZones': ('Patrol zones', MV, ''), 'a_changeUnitBehaviorAndAiType': ('Set behaviour and AI', U, ''),
 'a_attackAction': ('Attack', MV, ''), 'a_stop': ('Stop units', MV, ''), 'a_delete': ('Remove units', U, ''), 'a_killAction': ('Destroy units', U, ''),
 'a_dropOffUnits': ('Unload vehicle', MV, ''), 'a_loadCrewToTransport': ('Crew into vehicle', MV, ''), 'a_setFuelAndAmmo': ('Set fuel and ammo', U, ''),
 'a_setUnitGroupInZone': ('Group units in zone', U, ''), 'a_setGroupName': ('Set group name', U, ''), 'a_setIcon': ('Set icon or objective', MS, ''),
 'a_setVariable': ('Set variable', VA, ''), 'a_calculate': ('Calculate', VA, ''), 'a_showAnswers': ('Show dialogue with answers', MS, 'L'),
 'a_showMessage': ('Show message', MS, ''), 'a_waitEndMessage': ('Wait for message to end', MS, 'L'), 'a_showText': ('Show console text', MS, ''),
 'a_playSound': ('Play sound', MS, ''), 'a_gamePaused': ('Pause game', CA, ''), 'a_getUserCamera': ('Save camera', CA, ''),
 'a_setUserCamera': ('Restore camera', CA, 'L'), 'a_startScriptScene': ('Start scripted scene', CA, 'L'), 'a_endScriptScene': ('End scripted scene', CA, 'L'),
 'a_fading': ('Screen fade', CA, 'L'), 'a_workingPauseCutScene': ('Pause cut-scene', CA, ''), 'a_workingUnpauseCutScene': ('Resume cut-scene', CA, ''),
 'a_setCamera': ('Move camera', CA, 'L'), 'a_setCameraToDeadUnit': ('Camera to dead unit', CA, 'L'), 'a_attachCamera': ('Attach camera', CA, 'L'),
 'a_setNetworkCamera': ('Move camera (player)', NET, ''), 'a_switchZoneState': ('Zone on or off', ZM, ''), 'a_callReinforcement': ('Call reinforcement', RF, ''),
 'a_addDelayedReinforcement': ('Delayed reinforcement', RF, ''), 'a_clearDelayedReinforcement': ('Clear delayed reinforcements', RF, ''),
 'a_clearReinforcement': ('Clear reinforcement slots', RF, ''), 'a_setZonesCapture': ('Set zone owners', ZM, ''), 'a_makeAirstrike': ('Airstrike', RF, ''),
 'a_setAirstrikeCount': ('Airstrike count', RF, ''), 'a_explosion': ('Explosion', ZM, ''), 'a_smoke': ('Smoke screen', ZM, ''),
 'a_calculateTeamForceInZone': ('Count units in zone', VA, ''), 'a_calculateFightResult': ('Combat result', VA, ''),
 'a_setHeliDontStopBlades': ('Keep rotors running', U, ''), 'a_setMusicTheme': ('Music theme', MS, ''), 'a_completeAcheivement': ('Complete achievement', END, ''),
 'a_reservedUnits': ('Units to pool', U, ''), 'a_startAnimation': ('Start animation', U, ''), 'a_changeTeamsRelation': ('Team relations', U, ''),
 'a_endMission': ('End mission', END, ''), 'a_addAnswer': ('Add to list', VA, ''), 'a_removeAnswer': ('Remove from list', VA, ''),
 'a_setAmmoAndSpares': ('Set ammo and spares', U, ''), 'a_setCommunication': ('Talk available', MS, ''), 'a_setExclusiveTrigger': ('Exclusive trigger', FL, ''),
 'a_resetExclusiveTrigger': ('End exclusive trigger', FL, ''), 'a_attachTrailer': ('Attach trailer', U, ''), 'a_detachTrailer': ('Detach trailer', U, ''),
 'a_loadGroupToTransportGroup': ('Load group into transports', MV, ''), 'a_spawnAllUnitsFromGarrison': ('Spawn garrison', U, ''),
 'a_clearGarrison': ('Clear garrison', U, ''), 'a_spawnSpecialWeapon': ('Spawn special weapon', U, ''), 'a_repairYourself': ('Self-repair', U, ''),
 'a_controlPointSound': ('Sound on or off', MS, ''), 'a_landHeli': ('Land helicopter', MV, ''), 'a_manipulateSupplyPoint': ('Supply point', U, ''),
 'a_changeUnitSysnameParams': ('Group units by type', U, ''), 'a_setNetworkVictory': ('Side wins (network)', END, ''),
 'a_networkAddToPool': ('Add to garrison (player)', NET, ''), 'a_networkCallReinforcement': ('Call reinforcement (player)', NET, ''),
 'a_dropOffUnitsTo': ('Unload into zone or building', MV, ''), 'a_manipulateDecal': ('Decal on or off', ZM, ''), 'a_showNetworkMessage': ('Show message (player)', NET, ''),
 'a_showNetworkDialog': ('Show dialogue (player)', NET, ''), 'a_setNetworkIcon': ('Set icon (player)', NET, ''), 'a_changeUnitTags': ('Change tags', U, ''),
 'a_spawnAllUnitsFromPoolByTag': ('Spawn pool by tag', U, ''), 'a_enableEncyclopediaItem': ('Unlock encyclopedia entry', END, ''),
 'a_makeZone': ('Make zone', ZM, ''), 'a_smartMoveToBuilding': ('Occupy buildings', MV, ''), 'a_skirmishSetZonesCaptured': ('Set zone owners (skirmish)', ZM, ''),
 'a_loadCrewGroupToTechGroup': ('Crew group into vehicles', MV, ''), 'a_healSquadAction': ('Restore units', U, ''), 'a_setGroupNameByTag': ('Group by tag', U, ''),
 'a_showIntrotext': ('Intro text', MS, 'L'), 'a_makeSave': ('Autosave', END, ''), 'a_networkAddDelayedReinforcement': ('Delayed reinforcement (player)', NET, ''),
 'a_networkClearDelayedReinforcement': ('Clear delayed reinforcements (player)', NET, ''), 'a_networkClearReinforcement': ('Clear reinforcement slots (player)', NET, ''),
 'a_showTutorial': ('Show tutorial', MS, ''), 'a_callLegionCarrier': ('Legion carrier', RF, ''), 'a_addLegionReinforcement': ('Legion reinforcement slots', RF, ''),
 'a_addImprovements': ('Bonus indicator', ZM, ''), 'a_showZoneHighlight': ('Zone highlight', ZM, ''), 'a_showLegionReinforcementButton': ('Legion reinforcement button', RF, ''),
 'a_activateTriggerVariablesWindowAction': ('Variables window', VA, ''), 'a_activateTriggerVariableAction': ('Variable on HUD', VA, ''),
 # conditions
 'c_killedUnit': ('Unit destroyed', U, ''), 'c_killedAllEnemiesForTeam': ("Team's enemies destroyed", U, ''), 'c_killedAllUnitsForTeam': ('Team destroyed', U, ''),
 'c_killedOneUnitGroup': ('A unit of group destroyed', U, ''), 'c_killedUnitGroup': ('Group destroyed', U, ''), 'c_unitInZone': ('Unit in zone', ZM, ''),
 'c_groupInZone': ('Group in zone', ZM, ''), 'c_teamInZone': ('Team in zone', ZM, ''), 'c_triggerTimeOut': ('Pulse', FL, ''),
 'c_variableOperations': ('Compare variable', VA, ''), 'c_triggerState': ('Trigger listening', HID, 'H'), 'c_escortStop': ('Convoy arrived', MV, ''),
 'c_escortCrash': ('Convoy stuck', MV, ''), 'c_zonesCaptured': ('Zones owned', ZM, ''), 'c_enemySightedUnit': ('Unit spots an enemy', U, ''),
 'c_enemySightedGroup': ('Group spots an enemy', U, ''), 'c_unitTeam': ('Unit belongs to team', U, ''), 'c_groupTeam': ('Group belongs to team', U, ''),
 'c_escortLeaveUnit': ('Unit left convoy', MV, 'E'), 'c_showDialogEnd': ('Dialogue ended', MS, 'E'), 'c_showMessageEnd': ('Message ended', MS, 'E'),
 'c_unitLoadToTransport': ('Unit boarded', MV, 'E'), 'c_groupLoadToTransport': ('Group boarded', MV, 'E'), 'c_unitChassisBreak': ('Unit immobilised', U, ''),
 'c_buildingTeam': ('Building holds', ZM, ''), 'c_unitUnderAttack': ('Unit under attack', U, ''), 'c_groupUnderAttack': ('Group under attack', U, ''),
 'c_sightedCondition': ('Spotted', U, ''), 'c_attackedCondition': ('Attacked by', U, 'E'), 'c_onGetDamagedCondition': ('Damaged by', U, 'E'),
 'c_startTalkCondition': ('Talk started', MS, 'E'), 'c_killUnitFromTeam': ('A unit of team killed', U, 'E'), 'c_checkLocation': ('Unit type in pool', U, ''),
 'c_supplyPercent': ('Fuel or ammo below', U, ''), 'c_checkLocationByTag': ('Tagged unit in pool', U, ''), 'c_destroyObject': ('Object destroyed', ZM, 'E'),
 'c_zonesSideCaptured': ('Zones owned by side', ZM, ''), 'c_taskTimeout': ('Objective timer ran out', MS, ''), 'c_existedUnits': ('Units exist', U, ''),
}
GM_TITLES = {   # the campaign maps' own actions and conditions (global_map.swt): Global map category (📄5.2g §12.11)
 'a_gmActivatePoint': 'Point on or off', 'a_gmActivatePointRoads': 'Point roads on or off', 'a_gmSetPlayerMarkerToPoint': 'Player marker to point',
 'a_gmStartMission': 'Start mission', 'a_gmPausePlayerMarker': 'Pause player marker', 'a_gmAddUnitToPool': 'Add unit to garrison',
 'a_gmAddResourceToPoint': 'Add resource to point', 'a_gmAddUnitToCityShop': 'Add unit to shop', 'a_gmSetCityShop': 'Set shop', 'a_gmAddTask': 'Add task',
 'a_gmRemoveTask': 'Remove task', 'a_gmDeleteUnitFromCityShop': 'Remove unit from shop', 'a_gmEnableCityShop': 'Shop on or off',
 'a_gmSetBuyFilterCityShop': 'Shop filter', 'a_gmChangeActivities': 'Activity on or off', 'a_gmPlayerItemAction': 'Player item', 'a_gmShopItemAction': 'Shop item',
 'a_gmSetNameBySysname': 'Point name', 'a_gmChangeUnitTags': 'Garrison unit tags', 'a_gmMoveUnitFromPools': 'Move unit between pools',
 'a_gmFlushResourceToPoint': 'Clear resource at point', 'a_gmEnableTraining': 'Training on or off', 'c_GMPlayerMarkerReachPoint': 'Player marker reached point',
 'c_GMPlayerMarkerLeftPoint': 'Player marker left point', 'c_GMStartActivity': 'Activity chosen', 'c_gmCheckPlayItem': 'Player has item',
 'a_attackFaction': 'Faction attacks faction', 'a_attackPoint': 'Faction attacks region', 'a_capturePointAction': 'Faction captures region',
 'a_captureTeamAction': 'Faction takes all sectors', 'a_changePointForceAction': 'Region strength', 'a_changePointResourcesAction': 'Region resources',
 'a_changePointSpawnsAction': 'Region level', 'a_resistanceGMAnnexationPoint': 'Faction annexes region', 'a_resistanceGMAnnexationTeam': 'Faction annexes faction',
 'a_resistanceGMDeepRaidPoint': 'Faction raids faction', 'a_waitTurnAction': 'Wait turns', 'c_gmHavePoints': 'Faction has sectors',
 'c_gmPointTeam': 'Region belongs to faction', 'c_gmTeamDestroyed': 'Faction destroyed'}
TWIN = {'a_networkCallReinforcement': 'a_callReinforcement', 'a_networkAddDelayedReinforcement': 'a_addDelayedReinforcement',
        'a_networkClearDelayedReinforcement': 'a_clearDelayedReinforcement', 'a_networkClearReinforcement': 'a_clearReinforcement',
        'a_setNetworkCamera': 'a_setCamera', 'a_showNetworkMessage': 'a_showMessage', 'a_setNetworkIcon': 'a_setIcon',
        'a_showNetworkDialog': 'a_showAnswers', 'a_networkAddToPool': 'a_gmAddUnitToPool'}
FLIP = ('c_variableOperations', 'c_triggerState')
MIDCHAIN = {'c_killedUnit': 'alive', 'c_killedUnitGroup': 'alive', 'c_unitInZone': 'object_in', 'c_groupInZone': 'object_in',
            'c_buildingTeam': 'object_in', 'c_teamInZone': 'team_in_zone', 'c_variableOperations': 'compare'}
OBJ = lambda *kinds: {k: t for k, t in zip(('team', 'group', 'unit', 'sysname', 'name', 'zone', 'building', 'transport'),
                                           ('team_name', 'group_name', 'unit_name', 'sysname', 'unit_name', 'zone_name', 'building_name', 'unit_name')) if k in kinds}
BY = lambda sel, *kinds: dict(select=sel, types=OBJ(*kinds))
P = {   # per-parameter metadata: {sysname: {index: {...}}}
 'a_moveUnits': {3: dict(by=BY(2, 'zone', 'building', 'transport'))},
 'a_attackAction': {3: dict(by=BY(2, 'unit', 'zone'))},
 'a_setIcon': {3: dict(by=dict(select=2, types=dict(zone='zone_name', building='building_name', unit='unit_name', group='group_name', group_member='group_name', unit_set='text')))},
 'a_setNetworkIcon': {3: dict(by=dict(select=2, types=dict(zone='zone_name', building='building_name', unit='unit_name', group='group_name', group_member='group_name', unit_set='text')))},
 'a_sitDownInBuildingOrTransport': {3: dict(by=BY(2, 'building', 'transport', 'zone'))},
 'a_setCamera': {1: dict(by=BY(0, 'unit', 'building', 'zone'))}, 'a_setNetworkCamera': {1: dict(by=BY(0, 'unit', 'building', 'zone'))},
 'a_attachCamera': {1: dict(by=BY(0, 'unit', 'sysname', 'building', 'zone'))},
 'c_buildingTeam': {2: dict(by=BY(1, 'team', 'group', 'unit', 'sysname'))},
 'c_sightedCondition': {1: dict(by=BY(0, 'team', 'group', 'unit')), 3: dict(by=BY(2, 'team', 'group', 'unit'))},
 'c_attackedCondition': {1: dict(by=BY(0, 'team', 'group', 'unit')), 3: dict(by=BY(2, 'team', 'group', 'unit'))},
 'c_onGetDamagedCondition': {1: dict(by=BY(0, 'team', 'group', 'unit')), 3: dict(by=BY(2, 'team', 'group', 'unit'))},
 'a_gotoIfObjectIn': {1: dict(by=BY(0, 'zone', 'building')), 3: dict(by=BY(2, 'sysname', 'name', 'group'))},
 'a_gotoIfObjectAlive': {1: dict(by=BY(0, 'sysname', 'name', 'group'))},
 'a_changeUnitTags': {1: dict(by=BY(0, 'name', 'sysname', 'group'))},
 'a_makeZone': {1: dict(subtype='number'), 3: dict(by=BY(2, 'unit', 'building', 'group')), 5: dict(subtype='number'), 6: dict(subtype='number'),
                7: dict(subtype='number'), 8: dict(subtype='number')},
 'a_manipulateSupplyPoint': {1: dict(by=BY(0, 'unit', 'group'))}, 'a_healSquadAction': {1: dict(by=BY(0, 'unit', 'group', 'sysname'))},
 'a_smartMoveToBuilding': {1: dict(by=BY(0, 'unit', 'group')), 2: dict(subtype='number')},
 'a_addImprovements': {1: dict(by=BY(0, 'zone', 'unit', 'building')), 3: dict(subtype='number')},
 'c_existedUnits': {1: dict(by=BY(0, 'team', 'group', 'unit'))}, 'c_killedUnit': {1: dict(by=BY(0, 'unit', 'sysname'))},
 'c_unitInZone': {2: dict(by=BY(1, 'unit', 'sysname'))}, 'a_setCommunication': {1: dict(by=BY(0, 'sysname', 'name'))},
 'c_startTalkCondition': {1: dict(by=BY(0, 'sysname', 'name'))},
 'a_gotoIf': {0: dict(subtype='expression')}, 'a_calculate': {0: dict(subtype='expression')}, 'c_taskTimeout': {0: dict(subtype='key')},
 'a_showIntrotext': {0: dict(subtype='key')}, 'a_calculateFightResult': {0: dict(subtype='expression')},
}
PAIRS = ('a_moveUnits', 'a_sitDownInBuildingOrTransport', 'a_changeTeamForUnits', 'a_setUnitPatrolZones', 'a_changeUnitBehaviorAndAiType', 'a_attackAction',
         'a_stop', 'a_delete', 'a_killAction', 'a_dropOffUnits', 'a_setFuelAndAmmo', 'a_setGroupName', 'a_dropOffUnitsTo', 'a_repairYourself',
         'a_landHeli', 'a_controlPointSound')
HUD = ['force', 'team1_points', 'team2_points', 'force_elimination', 'civs_alive', 'local_forces']

def build():
    E = {}
    for k, (title, cat, fl) in T.items():
        e = dict(title=title, category=cat)
        if 'L' in fl: e['latent'] = True
        if 'H' in fl: e['hidden'] = True
        if k.startswith('c_'):
            e['kind'] = 'event' if 'E' in fl else 'state'
            e['not'] = 'refuse' if 'E' in fl else 'flip' if k in FLIP else 'param'      # param falls back to refuse when not invertible (catalogue)
            if k in MIDCHAIN: e['midchain'] = MIDCHAIN[k]
        if k in TWIN: e['twin'] = TWIN[k]
        E[k] = e
    for k, title in GM_TITLES.items():
        E[k] = dict(title=title, category=GM, **(dict(kind='state', not_='param') if k.startswith('c_') else {}))
        if 'not_' in E[k]: E[k]['not'] = E[k].pop('not_')
    for k, ps in P.items(): E.setdefault(k, {})['params'] = {str(i): v for i, v in ps.items()}
    for k in PAIRS:
        E[k].setdefault('params', {}).setdefault('0', {})['pair'] = 1; E[k]['params'].setdefault('1', {})['pair'] = 0
    return dict(version=1, note='made by script/make_meta.py; edit there', entries=dict(sorted(E.items())), hud_variables=HUD)

if __name__ == '__main__':
    d = build(); os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump(d, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1); print('wrote', os.path.abspath(OUT), len(d['entries']), 'entries')
