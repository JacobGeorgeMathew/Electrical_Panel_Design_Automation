"""Trusted diagnosis under the pinned bundled Python, not an application worker."""
import json
import math
import os
from pathlib import Path
import sys

sys.path.insert(0,os.environ['PATH_TO_FREECAD_LIBDIR'])
import FreeCAD as App
import Part
import MeshPart


def vec(p):return App.Vector(*p)
def sub(a,b):return tuple(x-y for x,y in zip(a,b))
def add(a,b):return tuple(x+y for x,y in zip(a,b))
def mul(a,n):return tuple(x*n for x in a)
def unit(a):return mul(a,1/math.sqrt(sum(x*x for x in a)))


def main():
    data=json.loads(Path(sys.argv[1]).read_text())
    route=data['pdm']['routes'][0]
    points=[tuple(p[k] for k in ('x','y','z')) for p in route['geometry']['centerline']]
    source=[tuple(p[k] for k in ('x','y','z')) for p in route['waypoints']]
    radius=route['wire_diameter_mm']/2
    edges=[];cursor=source[0];radii=iter(route['geometry']['bend_radii_mm'])
    for a,b,c in zip(source,source[1:],source[2:]):
        u,v=unit(sub(a,b)),unit(sub(c,b));angle=math.acos(max(-1,min(1,sum(x*y for x,y in zip(u,v)))))
        if angle>math.pi-1e-6:continue
        r=next(radii);trim=r/math.tan(angle/2)
        entry,exit=add(b,mul(u,trim)),add(b,mul(v,trim))
        centre=add(b,mul(unit(add(u,v)),r/math.sin(angle/2)))
        mid=add(centre,mul(unit(add(unit(sub(entry,centre)),unit(sub(exit,centre)))),r))
        if math.dist(cursor,entry)>1e-7:edges.append(Part.makeLine(vec(cursor),vec(entry)))
        edges.append(Part.Arc(vec(entry),vec(mid),vec(exit)).toShape());cursor=exit
    if math.dist(cursor,source[-1])>1e-7:edges.append(Part.makeLine(vec(cursor),vec(source[-1])))
    profile=Part.Wire([Part.makeCircle(radius,vec(source[0]),vec(sub(source[1],source[0])))])
    results=[]
    for kind,spine in [('sampled',Part.Wire(Part.makePolygon([vec(p) for p in points]).Edges)),
                        ('analytic',Part.Wire(edges))]:
        for mode,frenet in ((0,False),(1,False),(2,False),(1,True)):
            try:
                shape=spine.makePipeShell([profile],True,frenet,mode)
                mesh=MeshPart.meshFromShape(Shape=shape,LinearDeflection=.1,AngularDeflection=.5,Relative=False)
                mesh_count=(len(mesh.Points),len(mesh.Facets))
                vertices,triangles=shape.tessellate(.1)
                results.append(dict(kind=kind,mode=mode,frenet=frenet,valid=shape.isValid(),solids=len(shape.Solids),
                    volume=shape.Volume,vertices=len(vertices),triangles=len(triangles),
                    meshpart_points=mesh_count[0],meshpart_facets=mesh_count[1],
                    surfaces=sorted({type(f.Surface).__name__ for f in shape.Faces})))
            except Exception as error:results.append(dict(kind=kind,mode=mode,error=type(error).__name__))
    print(json.dumps(dict(route_id=route['id'],minimum_bend=min(route['geometry']['bend_radii_mm']),
        radius=radius,waypoints=source,results=results),indent=2))


if __name__=='__main__':main()
