using System.Globalization;
using System.Text.Json;
using ACadSharp;
using ACadSharp.Entities;
using ACadSharp.Objects;
using ACadSharp.Tables;
using ACadSharp.XData;
using CSMath;

namespace CblAcadSharpPoc;

// Edits in the sheets (paper space), their viewports, and solids.
internal static partial class Program
{
    // Where an operation works: the model, or the sheet whose block "space" names.
    private static BlockRecord SpaceOf(CadDocument document, JsonElement op)
    {
        if (!op.TryGetProperty("space", out var value) || value.ValueKind != JsonValueKind.String) return document.ModelSpace;
        var name = value.GetString();
        return SheetsOf(document).FirstOrDefault(x => string.Equals(x.Name, name, StringComparison.OrdinalIgnoreCase))
            ?? throw new InvalidDataException($"sheet not found: {name}");
    }

    private static IEnumerable<BlockRecord> SheetsOf(CadDocument document) => (document.Layouts ?? Enumerable.Empty<Layout>())
        .Where(x => x.IsPaperSpace && x.AssociatedBlock != null).Select(x => x.AssociatedBlock).Distinct();

    // ---- viewports ----

    // A viewport is an upright rectangle: it moves, grows and is mirrored in place.  What
    // it shows goes with it and turns with it, but is not mirrored.  Turned at a slant, its
    // frame is the nearest upright one; that of a turned outline comes as "viewport".
    private static void TransformViewport(Viewport viewport, Similarity m)
    {
        double turn = NormalizeAngle(m.Rotation), quarters = turn / (Math.PI / 2);
        int quarter = (int)Math.Round(quarters) % 4;
        if (Math.Abs(quarters - Math.Round(quarters)) < 1e-7) turn = quarter * Math.PI / 2;
        double width = viewport.Width * m.Scale, height = viewport.Height * m.Scale;
        double perPaper = viewport.Height > 0 ? viewport.ViewHeight / viewport.Height : 1;
        viewport.Center = new XYZ(m.Point(new XY(viewport.Center.X, viewport.Center.Y)).X, m.Point(new XY(viewport.Center.X, viewport.Center.Y)).Y, viewport.Center.Z);
        if (quarter % 2 == 1) (width, height) = (height, width);
        viewport.Width = width; viewport.Height = height;
        // Scaled, the frame keeps showing the same: its view scale grows with it.
        viewport.ViewHeight = perPaper / m.Scale * height;
        if (!m.Mirror && turn != 0)
        {
            viewport.TwistAngle = NormalizeAngle(viewport.TwistAngle + turn);
            double c = Math.Cos(turn), s = Math.Sin(turn), x = viewport.ViewCenter.X, y = viewport.ViewCenter.Y;
            viewport.ViewCenter = new XY(c * x - s * y, s * x + c * y);
        }
        if (viewport.Boundary != null) TransformEntity(viewport.Boundary, m);
    }

    private static Viewport CreateViewport(CadDocument document, JsonElement op)
    {
        var viewport = new Viewport
        {
            Layer = ResolveLayer(document, op), LensLength = 50, CircleZoomPercent = 1000,
            Status = ViewportStatusFlags.UcsIconVisibility | ViewportStatusFlags.UcsIconAtOrigin | ViewportStatusFlags.CurrentlyAlwaysEnabled,
            SnapSpacing = new XY(10, 10), GridSpacing = new XY(10, 10), ViewDirection = XYZ.AxisZ, ViewTarget = XYZ.Zero,
        };
        ApplyEntityDisplayProperties(document, viewport, op);
        SetViewport(document, viewport, op);
        if (!(viewport.Width > 0 && viewport.Height > 0 && viewport.ViewHeight > 0)) throw new InvalidDataException("viewport without a size");
        return viewport;
    }

    // The first viewport of a sheet is the sheet itself: one that was never opened has
    // none yet and gets it before its first window.
    private static bool EnsureSheetFrame(BlockRecord sheet)
    {
        if (sheet.Entities.OfType<Viewport>().Any()) return false;
        double width = sheet.Layout?.PaperWidth ?? 0, height = sheet.Layout?.PaperHeight ?? 0;
        if (!(width > 0 && height > 0)) (width, height) = (420, 297);
        if (sheet.Layout?.PaperRotation is PlotRotation.Degrees90 or PlotRotation.Degrees270) (width, height) = (height, width);
        sheet.Entities.Add(new Viewport
        {
            Center = new XYZ(width / 2, height / 2, 0), Width = width * 1.1, Height = height * 1.1, ViewCenter = new XY(width / 2, height / 2), ViewHeight = height * 1.1,
            LensLength = 50, CircleZoomPercent = 1000, SnapSpacing = new XY(10, 10), GridSpacing = new XY(10, 10), ViewDirection = XYZ.AxisZ, ViewTarget = XYZ.Zero,
            Status = ViewportStatusFlags.UcsIconVisibility | ViewportStatusFlags.CurrentlyAlwaysEnabled | (ViewportStatusFlags)0x80000,
        });
        return true;
    }

    // Its frame on the sheet (centre, width, height), what it shows (view centre and
    // height, turned by "twist"), on or off, locked, and the layers it hides.
    private static void SetViewport(CadDocument document, Viewport viewport, JsonElement op)
    {
        if (op.TryGetProperty("center", out _)) { var c = ReadPoint(op, "center"); viewport.Center = new XYZ(c.X, c.Y, viewport.Center.Z); }
        double width = ReadDouble(op, "width", viewport.Width), height = ReadDouble(op, "height", viewport.Height);
        if (!(width > 0 && height > 0)) throw new InvalidDataException("viewport without a size");
        viewport.Width = width; viewport.Height = height;
        var view = ReadDouble(op, "viewHeight", viewport.ViewHeight);
        if (!(view > 0)) throw new InvalidDataException("viewport without a view");
        viewport.ViewHeight = view;
        if (op.TryGetProperty("viewCenter", out _)) { var c = ReadPoint(op, "viewCenter"); viewport.ViewCenter = new XY(c.X, c.Y); }
        if (op.TryGetProperty("twist", out _)) viewport.TwistAngle = NormalizeAngle(ReadDouble(op, "twist", viewport.TwistAngle));
        // Where the model is looked at from; a camera stays as it is otherwise.
        if (op.TryGetProperty("viewDirection", out _))
        {
            var direction = ReadPoint(op, "viewDirection");
            if (!double.IsFinite(direction.X + direction.Y + direction.Z) || direction.GetLength() < 1e-12) throw new InvalidDataException("viewport without a direction");
            viewport.ViewDirection = direction;
            viewport.ViewTarget = op.TryGetProperty("viewTarget", out _) ? ReadPoint(op, "viewTarget") : viewport.ViewTarget;
            viewport.Status &= ~ViewportStatusFlags.PerspectiveMode;
        }
        void Flag(string name, ViewportStatusFlags flag, bool whenTrue)
        {
            if (!op.TryGetProperty(name, out var value) || value.ValueKind is not (JsonValueKind.True or JsonValueKind.False)) return;
            viewport.Status = value.GetBoolean() == whenTrue ? viewport.Status | flag : viewport.Status & ~flag;
        }
        Flag("on", ViewportStatusFlags.ViewportOff, false);
        Flag("viewLocked", ViewportStatusFlags.ViewportZoomLocking, true);
        if (op.TryGetProperty("frozenLayers", out var frozen) && frozen.ValueKind == JsonValueKind.Array)
        {
            var names = frozen.EnumerateArray().Select(x => x.GetString() ?? string.Empty).ToHashSet(StringComparer.OrdinalIgnoreCase);
            viewport.FrozenLayers.Clear();
            viewport.FrozenLayers.AddRange(document.Layers.Where(x => names.Contains(x.Name)));
        }
    }

    // "viewport": what a moved or copied viewport shows now, next to its transform.
    private static void SetView(CadDocument document, Entity entity, JsonElement op)
    {
        if (entity is Viewport viewport && op.TryGetProperty("viewport", out var view) && view.ValueKind == JsonValueKind.Object) SetViewport(document, viewport, view);
    }

    // A copied viewport shows with the drawing's own layers and visual style, through its
    // own outline.  One of the drawing as it was opened takes the layers by their names.
    private static void FinishViewportCopy(CadDocument document, Viewport source, Viewport copy, BlockRecord space)
    {
        bool own = ReferenceEquals(source.Document, document);
        if (own) copy.VisualStyle = source.VisualStyle;
        var names = source.FrozenLayers.Select(x => x.Name).ToHashSet(StringComparer.OrdinalIgnoreCase);
        copy.FrozenLayers.Clear();
        copy.FrozenLayers.AddRange(document.Layers.Where(x => names.Contains(x.Name)));
        copy.Boundary = null;
        if (source.Boundary == null) return;
        copy.Boundary = (Entity)source.Boundary.Clone();
        space.Entities.Add(copy.Boundary);
    }

    // ---- solids ----

    private static void PlaceSolid(ModelerGeometry solid, Similarity m, double dz = 0)
    {
        if (solid.AcisData == null || solid.AcisData.Length == 0) throw new NotSupportedException($"Move is not supported for {solid.GetType().Name} (no data)");
        solid.ReplaceAcisData(new AcisBody(solid.AcisData).Transformed(m.A, m.B, m.C, m.D, m.E, m.F, dz));
        solid.Point = m.Point(solid.Point) + new XYZ(0, 0, dz);
    }

    // "lift": how much higher a solid lies now than its transform puts it.
    private static void Lift(Entity entity, JsonElement op)
    {
        double lift = ReadDouble(op, "lift", 0);
        if (lift == 0) return;
        if (entity is not ModelerGeometry solid) throw new NotSupportedException($"Lift is not supported for {entity.GetType().Name}");
        PlaceSolid(solid, new Similarity(1, 0, 0, 1, 0, 0), lift);
    }

    private const string WiresAppId = "CBL_WIRES";

    // For the editor's picture (--wires): objects the DXF writer leaves out or writes as
    // something the editor does not draw -- solids, regions, meshes -- become the lines of
    // their edges, each marked with the kind and the handle of its object.
    private static int DrawWires(CadDocument document, List<object> notifications)
    {
        AttachStoredAcis(document);
        int drawn = 0;
        var sides = SideViews(document);
        long left = 2_000_000; // points the picture may hold: a damaged file does not fill the memory
        long exact = 12_000_000; // letters the exact shapes of solids may take
        foreach (var space in document.BlockRecords.ToList())
            foreach (var entity in space.Entities.Where(x => x is ModelerGeometry or Mesh or PolyfaceMesh or PolygonMesh).ToList())
            {
                var kind = entity switch { Solid3D => "3DSOLID", Region => "REGION", CadBody => "BODY", Mesh => "MESH", PolyfaceMesh => "POLYFACE", _ => "POLYGONMESH" };
                var handle = entity.Handle;
                List<List<XYZ>> lines;
                List<(int View, List<XYZ> Points)> deep = new();
                string? shape = null, why = null;
                try
                {
                    lines = PlanLines(WiresOf(entity));
                    // The faces of a solid, for joining and cutting it in the editor.
                    if (entity is Solid3D { AcisData.Length: > 0 } body)
                    {
                        try { shape = new AcisBody(body.AcisData).Brep(out why); }
                        catch (Exception ex) when (ex is not OutOfMemoryException) { why = "unreadable"; }
                        if (shape != null && (shape.Length > 1_500_000 || shape.Length > exact)) { shape = null; why = "too large"; }
                        exact -= shape?.Length ?? 0;
                    }
                    deep = SideLines(entity, ReferenceEquals(space, document.ModelSpace) ? sides : Array.Empty<XYZ>());
                    long size = lines.Sum(line => line.Count + 6L), more = deep.Sum(line => line.Points.Count * 2 + 9L);
                    if (size > left) throw new InvalidDataException("too many lines");
                    left -= size;
                    // Lines for views from the side only when sheets look from there, or while there is room.
                    if (more <= (sides.Count > 0 ? left : left / 4)) left -= more; else deep = new();
                }
                // The drawing opens without the picture of this one object.
                catch (Exception ex) when (ex is not OutOfMemoryException)
                {
                    notifications.Add(new { phase = "wires", type = "Warning", Message = $"No picture of {kind} {Hex(handle)}: {ex.Message}", exception = (string?)null });
                    lines = new();
                    deep = new();
                    shape = null;
                }
                bool first = true;
                var info = InfoOf(entity);
                if (lines.Count == 0 && entity is not ModelerGeometry) continue;
                foreach (var (view, line) in lines.Select(line => (View: -2, Points: line)).Concat(deep))
                {
                    var wire = new LwPolyline(line.Select(p => new LwPolyline.Vertex(p.X, p.Y)))
                    {
                        Layer = entity.Layer, Color = entity.Color, LineType = entity.LineType, LineWeight = entity.LineWeight,
                        LineTypeScale = entity.LineTypeScale, IsInvisible = entity.IsInvisible,
                    };
                    if (!document.AppIds.Contains(WiresAppId)) document.AppIds.Add(new AppId(WiresAppId));
                    space.Entities.Add(wire);
                    var marks = new List<ExtendedDataRecord> { new ExtendedDataString(kind), new ExtendedDataString(Hex(handle)) };
                    if (first && info != null)
                    {
                        // What is written on it, in pieces.
                        marks.Add(new ExtendedDataString("INFO"));
                        for (int i = 0; i < info.Length; i += 240) marks.Add(new ExtendedDataString(info.Substring(i, Math.Min(240, info.Length - i))));
                        info = null;
                    }
                    if (first && entity is Solid3D)
                    {
                        // Its exact shape on the first line, in pieces; or why there is none.
                        first = false;
                        marks.Add(new ExtendedDataString("BREP"));
                        if (shape == null) marks.Add(new ExtendedDataString("!" + (why ?? "no data")));
                        else for (int i = 0; i < shape.Length; i += 240) marks.Add(new ExtendedDataString(shape.Substring(i, Math.Min(240, shape.Length - i))));
                    }
                    if (view > -2)
                    {
                        // For viewports from the side only: the direction (0 0 0: any), then the height of each point.
                        var from = view < 0 ? XYZ.Zero : sides[view];
                        marks.Add(new ExtendedDataString("3D"));
                        foreach (double z in new[] { from.X, from.Y, from.Z }.Concat(line.Select(p => p.Z))) marks.Add(new ExtendedDataReal(z));
                    }
                    wire.ExtendedData.Add(document.AppIds[WiresAppId], marks);
                }
                if (entity is not ModelerGeometry) space.Entities.Remove(entity);
                if (lines.Count > 0) drawn++;
            }
        return drawn;
    }

    // The directions the sheets look at the model from other than from above.
    private static List<XYZ> SideViews(CadDocument document)
    {
        var views = new List<XYZ>();
        foreach (var viewport in document.BlockRecords.SelectMany(x => x.Entities).OfType<Viewport>())
        {
            var d = viewport.ViewDirection;
            if (!double.IsFinite(d.X + d.Y + d.Z) || d.GetLength() < 1e-12) continue;
            d = d.Normalize();
            if (d.Z > 1 - 1e-12 && (viewport.Status & ViewportStatusFlags.PerspectiveMode) == 0) continue;
            if (views.Count < 24 && !views.Any(x => x.DistanceFrom(d) < 1e-9)) views.Add(d);
        }
        return views;
    }

    private static List<(int View, List<XYZ> Points)> SideLines(Entity entity, IReadOnlyList<XYZ> sides)
    {
        var lines = entity is ModelerGeometry solid
            ? solid.AcisData is { Length: > 0 } ? new AcisBody(solid.AcisData).Lines(sides) : new()
            : WiresOf(entity).Select(line => (View: -1, Points: line)).ToList();
        return lines.Where(line => line.Points.Count > 1 && line.Points.All(p => double.IsFinite(p.X + p.Y + p.Z))).ToList();
    }

    private static List<List<XYZ>> WiresOf(Entity entity)
    {
        switch (entity)
        {
            case ModelerGeometry solid:
            {
                if (solid.AcisData is { Length: > 0 }) return new AcisBody(solid.AcisData).Lines();
                return new();
            }
            case Mesh mesh:
            {
                var sides = new HashSet<(int, int)>();
                foreach (var face in mesh.Faces)
                    for (int i = 0; i < face.Length; i++) { int a = face[i], b = face[(i + 1) % face.Length]; sides.Add(a < b ? (a, b) : (b, a)); }
                foreach (var edge in mesh.Edges) sides.Add(edge.Start < edge.End ? (edge.Start, edge.End) : (edge.End, edge.Start));
                return sides.Where(s => s.Item1 >= 0 && s.Item2 < mesh.Vertices.Count).Select(s => new List<XYZ> { mesh.Vertices[s.Item1], mesh.Vertices[s.Item2] }).ToList();
            }
            case PolyfaceMesh mesh:
            {
                var points = mesh.Vertices.Select(v => v.Location).ToList();
                var sides = new HashSet<(int, int)>();
                foreach (var face in mesh.Faces)
                {
                    var corners = new[] { face.Index1, face.Index2, face.Index3, face.Index4 }.Where(i => i != 0).ToArray();
                    // A side whose first corner is negative is not shown.
                    for (int i = 0; i < corners.Length; i++)
                    {
                        if (corners[i] < 0) continue;
                        int a = corners[i] - 1, b = Math.Abs(corners[(i + 1) % corners.Length]) - 1;
                        if (a < points.Count && b < points.Count && a != b) sides.Add(a < b ? (a, b) : (b, a));
                    }
                }
                return sides.Select(s => new List<XYZ> { points[s.Item1], points[s.Item2] }).ToList();
            }
            case PolygonMesh mesh:
            {
                var points = mesh.Vertices.Select(v => v.Location).ToList();
                int m = mesh.MVertexCount, n = mesh.NVertexCount;
                if (m < 2 || n < 2 || m * n > points.Count) return new();
                points = points.GetRange(points.Count - m * n, m * n);
                bool closedM = (mesh.Flags & PolylineFlags.ClosedPolylineOrClosedPolygonMeshInM) != 0, closedN = (mesh.Flags & PolylineFlags.ClosedPolygonMeshInN) != 0;
                var lines = new List<List<XYZ>>();
                for (int i = 0; i < m; i++) lines.Add(Enumerable.Range(0, closedN ? n + 1 : n).Select(j => points[i * n + j % n]).ToList());
                for (int j = 0; j < n; j++) lines.Add(Enumerable.Range(0, closedM ? m + 1 : m).Select(i => points[i % m * n + j]).ToList());
                return lines;
            }
            default: return new();
        }
    }

    // The lines as seen from above: what stands upright is a point and is left out, and
    // lines on top of each other are drawn once.
    private static List<List<XYZ>> PlanLines(List<List<XYZ>> lines)
    {
        var points = lines.SelectMany(x => x).ToList();
        if (points.Count == 0) return new();
        if (points.Any(p => !double.IsFinite(p.X) || !double.IsFinite(p.Y))) throw new InvalidDataException("points without a place");
        double size = Math.Max(points.Max(p => p.X) - points.Min(p => p.X), points.Max(p => p.Y) - points.Min(p => p.Y)), near = Math.Max(1e-9, size * 1e-7);
        var seen = new HashSet<string>(StringComparer.Ordinal);
        var result = new List<List<XYZ>>();
        string Key(IEnumerable<XYZ> line) => string.Join(';', line.Select(p => Math.Round(p.X / near / 10) + "," + Math.Round(p.Y / near / 10)));
        foreach (var line in lines)
        {
            var plan = new List<XYZ>();
            foreach (var p in line)
                if (plan.Count == 0 || Math.Abs(plan[^1].X - p.X) > near || Math.Abs(plan[^1].Y - p.Y) > near) plan.Add(new XYZ(p.X, p.Y, 0));
            if (plan.Count < 2) continue;
            // A curve seen from its side is a straight line there and back.
            if (plan.Count > 2 && Straight(plan, near) is { } straight) plan = straight;
            string forth = Key(plan), back = Key(Enumerable.Reverse(plan));
            if (!seen.Add(string.CompareOrdinal(forth, back) < 0 ? forth : back)) continue;
            result.Add(plan);
        }
        return result;
    }

    private static List<XYZ>? Straight(List<XYZ> line, double near)
    {
        var a = line[0];
        var b = line.MaxBy(p => (p.X - a.X) * (p.X - a.X) + (p.Y - a.Y) * (p.Y - a.Y));
        double dx = b.X - a.X, dy = b.Y - a.Y, length = Math.Sqrt(dx * dx + dy * dy);
        if (length <= near) return null;
        double from = 0, to = 0;
        foreach (var p in line)
        {
            double x = p.X - a.X, y = p.Y - a.Y;
            if (Math.Abs(x * dy - y * dx) / length > near) return null;
            double along = (x * dx + y * dy) / length;
            from = Math.Min(from, along); to = Math.Max(to, along);
        }
        XYZ At(double t) => new(a.X + dx / length * t, a.Y + dy / length * t, 0);
        return new() { At(from), At(to) };
    }
}
