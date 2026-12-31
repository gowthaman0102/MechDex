with vite(p,Cpath,True) as addr:
  finalOwner,finalIds=startJourney(addr,'after')
log('Compiled owner and geometry progression complete')
secondOwner,devRecords=startJourney(devbase,'development','Rotor Δ',0.125)
for record in devRecords:
 savedProject=next(row for row in api(secondOwner,'/projects') if row['id']==record['project'])
 assert savedProject['minimum']==0.125
 emit('persisted',dict(project=savedProject['id'],version=record['revision'],minimum=savedProject['minimum']))
secondOwner.context.close()
