"""Associate XDE labels with transferred solids by OCCT topology and location."""

import cadquery as cq
from OCP.StepBasic import StepBasic_ProductDefinition
from OCP.STEPConstruct import STEPConstruct_Tool
from OCP.StepRepr import StepRepr_NextAssemblyUsageOccurrence
from OCP.TCollection import TCollection_AsciiString, TCollection_ExtendedString
from OCP.TDataStd import TDataStd_Name
from OCP.TDF import TDF_Label, TDF_LabelSequence, TDF_Tool
from OCP.TDocStd import TDocStd_Document
from OCP.TopLoc import TopLoc_Location
from OCP.XCAFDoc import XCAFDoc_DocumentTool


def entry(label):
    value = TCollection_AsciiString()
    TDF_Tool.Entry_s(label, value)
    return value.ToCString()


def name(label):
    attr = TDataStd_Name()
    if label.FindAttribute(TDataStd_Name.GetID_s(), attr):
        return attr.Get().ToExtString().strip() or None


def matrix(loc):
    transform = loc.Transformation()
    return [[transform.Value(i, j) for j in range(1, 5)] for i in range(1, 4)]


def product(definition):
    if definition and definition.Formation() and definition.Formation().OfProduct():
        value = definition.Formation().OfProduct().Id()
        return value.ToCString() if value else None


def metadata(reader, parts):
    doc = TDocStd_Document(TCollection_ExtendedString("BinXCAF"))
    tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    if not reader.Transfer(doc):
        raise ValueError("XDE transfer unavailable")
    session = reader.Reader()
    model = session.StepModel()
    instance = {}
    step_tool = STEPConstruct_Tool(session.WS())
    for i in range(1, model.NbEntities() + 1):
        item = model.Value(i)
        if isinstance(item, StepRepr_NextAssemblyUsageOccurrence):
            label = reader.FindInstance_s(
                item, tool, step_tool, reader.GetShapeLabelMap()
            )
            if not label.IsNull():
                instance[entry(label)] = (
                    item.Id().ToCString() if item.Id() else None,
                    product(item.RelatedProductDefinition()),
                )
    roots = TDF_LabelSequence()
    tool.GetFreeShapes(roots)
    root_id = None
    if roots.Length() == 1 and session.NbRootsForTransfer() == 1:
        root = session.RootForTransfer(1)
        if isinstance(root, StepBasic_ProductDefinition):
            root_id = product(root)
    matched = [[] for _ in parts]

    def visit(label, parent, path):
        if len(path) > 64:
            raise ValueError("XDE depth")
        definition = TDF_Label()
        ref = tool.GetReferredShape_s(label, definition)
        if not ref:
            definition = label
        local = tool.GetLocation_s(label)
        world = parent.Multiplied(local)
        key = entry(label)
        instance_id, product_id = instance.get(key, (None, None))
        if not path and not product_id:
            product_id = root_id
        title = name(definition)
        generated = not title or title.startswith("Open CASCADE STEP translator")
        node = {
            "definition": entry(definition),
            "instance": key,
            "product_name": title,
            "product_id": product_id,
            "instance_name": name(label) if ref else None,
            "instance_id": instance_id,
            "local": matrix(local),
            "world": matrix(world),
        }
        path = [*path, node]
        children = TDF_LabelSequence()
        if tool.GetComponents_s(definition, children):
            for j in range(1, children.Length() + 1):
                visit(children.Value(j), world, path)
            return
        solids = cq.Shape.cast(tool.GetShape_s(definition).Located(world)).Solids()
        for k, solid in enumerate(solids):
            for i, part in enumerate(parts):
                if solid.isSame(part):
                    matched[i].append(
                        {
                            "path": path,
                            "solid_index": k,
                            "solid_count": len(solids),
                            "identity": "uncertain" if generated else "source",
                            "basis": "XDE topology and location",
                        }
                    )

    for j in range(1, roots.Length() + 1):
        visit(roots.Value(j), TopLoc_Location(), [])
    return [rows[0] if len(rows) == 1 else None for rows in matched]
