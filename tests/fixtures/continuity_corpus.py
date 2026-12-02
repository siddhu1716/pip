# Frozen retrieval tasks for a 200-note synthetic library; one correct source per query.
projects = [
('folding lamp','folding light',['brass knuckle','waxed linen','ash veneer','USB dimmer','felt washer'],['joint','cord covering','shell','brightness control','spacer']),
('travel camera','holiday camera',['canvas sling','amber filter','silent shutter','spare cell','foam divider'],['shoulder strap','warm glass','quiet shooting','backup battery','bag partition']),
('balcony garden','patio plants',['terra cotta','drip nozzle','coir mat','basil tray','shade cloth'],['pot material','watering tip','liner','seedlings','sun cover']),
('bike rack','cycle carrier',['through bolt','wall plate','rubber saddle','locking pin','reflective tape'],['fastener','bracket','padded support','security latch','visibility strip']),
('espresso station','coffee corner',['walnut tray','burr collar','steam wand','dial gauge','waste drawer'],['wood base','grinder ring','milk frother','pressure meter','grounds bin']),
('reading nook','book corner',['wool cushion','task lamp','oak ledge','acoustic felt','linen curtain'],['seat pad','reading light','shelf','sound panel','window fabric']),
('field recorder','outdoor audio kit',['foam windscreen','tripod foot','lav capsule','stereo cable','zip pouch'],['wind shield','stand','clip microphone','patch lead','carry case']),
('desktop robot','desk companion',['magnetic mount','OLED panel','mute switch','soft feet','status light'],['detachable bracket','eye display','microphone cutoff','rubber pads','recording indicator']),
('sewing bench','stitching table',['needle chart','thread rack','metal bobbin','blade guard','seam guide'],['needle sizes','spool holder','thread reel','cutter cover','straight edge']),
('keyboard case','typing enclosure',['switch plate','gasket strip','rotary encoder','damping foam','braided cable'],['key frame','seal','volume knob','sound lining','woven lead'])]
kinds = [
('Decision','I picked this option for the prototype.','What did I pick for'),
('Alternative','Keep this backup option in reserve.','What was my backup for'),
('Open question','The supplier still needs to confirm the dimensions.','What was I waiting to find out about'),
('Bench test','Verify fit under repeated use before assembly.','How did I plan to check')]
def corpus():
 rows=[];queries=[]
 for i,(project,alias,terms,aliases) in enumerate(projects):
  for j,(term,synonym) in enumerate(zip(terms,aliases)):
   ids=[]
   for k,(label,body,_) in enumerate(kinds):
    ident=f'P{len(rows)+1:03}';ids.append(ident)
    note=f'{ident} {project} | {term} | {label}. {body}'
    rows.append((project,note))
   target=(i+j)%4
   family=(i+j)%3
   proj=[project,project,alias][family]
   item=[term,synonym,synonym][family]
   queries.append((['literal','partial paraphrase','full paraphrase'][family],
                   f'{kinds[target][2]} the {item} on my {proj}?',ids[target]))
 return rows,queries