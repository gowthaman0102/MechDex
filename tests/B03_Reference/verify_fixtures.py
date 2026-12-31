"""Independent B03 fixture builder and checker. No MechDex application imports."""
import argparse
import json
import math
from pathlib import Path
import cadquery as cq

ROOT=Path(__file__).resolve().parent
X=(1,0,0)
Y=(0,1,0)


def box(p, dims):
    return cq.Solid.makeBox(*dims,p)


def cases():
    # Coordinates are in mm. Each installed body is stored at its destination.
    for name, y, width, x, thickness, result, gap in [
        ("install_blocked",5,20,100,20,"blocked",0),
        ("install_corrected",30,20,100,20,"clear",10),
        ("install_tangent",20,20,100,20,"contact",0),
        ("install_narrow",5,1,73.125,.25,"blocked",0),
    ]:
        moving=box((200,0,0),(width,20,20))
        obstacle=box((x,y,5),(thickness,10,10))
        sweep=box((0,0,0),(200+width,20,20))
        entry=x-width
        leave=x+thickness
        expected=dict(state=result, minimum_gap_mm=gap, swept_overlap_mm3=thickness*100 if result=="blocked" else 0,
                      start_gap_mm=math.hypot(entry,max(0,y-20)),
                      end_gap_mm=math.hypot(200-leave,max(0,y-20)))
        if result=="blocked":
            expected["positive_overlap_open_interval_mm"]=[entry,leave]
        spec=dict(kind="installation",stored_pose="end",direction=X,travel_mm=200,
                  body="rectangular solid",start_translation_from_stored_mm=(-200,0,0))
        yield name,moving,obstacle,sweep,spec,expected
    for name,offset in [("remove_blocked",65),("remove_clear",110)]:
        moving=cq.Solid.makeCylinder(60,18,(0,0,0),X)
        obstacle=cq.Solid.makeCylinder(18,210,(36+offset,-105,0),Y)
        sweep=cq.Solid.makeCylinder(60,108,(0,0,0),X)
        spec=dict(kind="removal",stored_pose="start",direction=X,travel_mm=90,
                  body="cylinder along +X",start_translation_from_stored_mm=(0,0,0))
        expected=dict(state="blocked" if offset==65 else "clear",start_gap_mm=offset,
                      end_gap_mm=max(0,offset-90),minimum_gap_mm=max(0,offset-90))
        if offset==65:
            expected["first_contact_travel_mm"]=65
        yield name,moving,obstacle,sweep,spec,expected
    for label,y in [("blocked",13),("clear",26)]:
        target=box((0,0,0),(20,20,20))
        obstacle=box((28,y,8),(10,3,4))
        for kind in ["service","tool"]:
            if kind=="service":
                volume=box((20,0,0),(25,20,20))
                descr=dict(shape="box",min_corner_mm=[20,0,0],size_mm=[25,20,20])
                expected=dict(state=label,minimum_gap_mm=max(0,y-20),swept_overlap_mm3=120 if y==13 else 0)
            else:
                volume=cq.Solid.makeCylinder(5,25,(20,10,10),X)
                descr=dict(shape="cylinder",base_mm=[20,10,10],axis=X,length_mm=25,radius_mm=5)
                expected=dict(state=label,minimum_gap_mm=max(0,y-15))
            spec=dict(kind=kind,body="reference cube",envelope=descr,
                      scope="static volume against obstacle only; reference attachment face exempt")
            yield kind+"_"+label,target,obstacle,volume,spec,expected


def near(actual,expected,field):
    if not math.isclose(actual,expected,rel_tol=1e-8,abs_tol=1e-6):
        raise AssertionError((field,actual,expected))


def center(s):
    return [round(v,8) for v in s.Center().toTuple()]


def verify(build):
    folder=ROOT/"step"
    if build:
        folder.mkdir(exist_ok=True)
    definitions=[]
    measured=[]
    for name,body,obstacle,envelope,spec,want in cases():
        path=folder/(name+".step")
        if build:
            cq.Compound.makeCompound([body,obstacle]).exportStep(str(path))
        solids=cq.importers.importStep(str(path)).solids().vals()
        if len(solids)!=2 or not all(s.isValid() for s in solids):
            raise ValueError("Expected two valid solids in "+name)
        solids.sort(key=lambda s:math.dist(center(s),center(body)))
        target,block=solids
        for s,ref in [(target,body),(block,obstacle)]:
            near(math.dist(center(s),center(ref)),0,name)
            near(s.Volume(),ref.Volume(),name)
        gap=envelope.distance(block)
        vol=envelope.intersect(block).Volume()
        state="blocked" if vol>1e-6 else "contact" if gap<=1e-7 else "clear"
        got=dict(state=state,minimum_gap_mm=gap,swept_overlap_mm3=vol)
        if state!=want["state"]:
            raise AssertionError((name,state,want))
        if "travel_mm" in spec:
            start=target.translate(spec["start_translation_from_stored_mm"])
            got.update(start_gap_mm=start.distance(block),
                       end_gap_mm=start.translate((spec["travel_mm"],0,0)).distance(block))
            if "positive_overlap_open_interval_mm" in want:
                a,b=want["positive_overlap_open_interval_mm"]
                for t in [a,b]:
                    pose=start.translate((t,0,0))
                    near(pose.distance(block),0,name)
                    near(pose.intersect(block).Volume(),0,name)
                if start.translate(((a+b)/2,0,0)).intersect(block).Volume()<=1e-6:
                    raise AssertionError("Intermediate overlap missing")
            if "first_contact_travel_mm" in want:
                pose=start.translate((want["first_contact_travel_mm"],0,0))
                near(pose.distance(block),0,name)
                near(pose.intersect(block).Volume(),0,name)
        for field in got.keys()&want.keys()-{"state"}:
            near(got[field],want[field],field)
        definitions.append(dict(file="step/"+path.name,frame="world",units="mm",
                                target_centroid_mm=center(target),obstacle_centroid_mm=center(block),
                                inputs=spec,expected=want))
        measured.append(dict(file=path.name,**got))
        print(f"{name:20s} {state:8s} gap={gap:.6g} mm  envelope overlap={vol:.9g} mm^3")
    expected_path=ROOT/"cases.json"
    if build:
        expected_path.write_text(json.dumps(definitions,indent=2)+"\n",encoding="utf8")
        (ROOT/"reference_measurements.json").write_text(json.dumps(measured,indent=2)+"\n",encoding="utf8")
    elif json.loads(expected_path.read_text(encoding="utf8"))!=json.loads(json.dumps(definitions)):
        raise ValueError("Fixture manifest changed")
    print("PASS",len(measured),"reference cases. MechDex application was not invoked.")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--build",action="store_true",help="Regenerate STEP samples and reference data in this directory.")
    verify(parser.parse_args().build)
