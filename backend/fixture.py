import cadquery as c
from pathlib import Path
def fixture(gap):
    cover=c.Solid.makeCylinder(60,18,c.Vector(0,0,0),c.Vector(1,0,0))
    pipe=c.Solid.makeCylinder(18,210,c.Vector(36+gap,-105,0),c.Vector(0,1,0))
    return c.Compound.makeCompound([cover,pipe])
if __name__=='__main__':
    Path('samples').mkdir(exist_ok=True)
    for g in [65,110,-5]:fixture(g).exportStep(f'samples/gap_{g}.step')
