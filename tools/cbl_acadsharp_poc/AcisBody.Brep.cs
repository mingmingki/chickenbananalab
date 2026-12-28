using System.Globalization;
using System.Text;
using CSMath;

namespace CblAcadSharpPoc;

// A solid as exact faces and edges for the editor, which joins and cuts solids itself:
//   {"m":[turn (9), place (3), scale],"V":[x,y,z,...],"E":[[a,b] or [a,b,centre,normal,major,ratio,t0,t1] or
//         [a,b,"b",degree,[knots],[points],[weights] or 0, 1 when the edge runs against it, 1 when two faces cross in it]],
//    "S":[["p",point,normal] | ["c",centre,axis,major,ratio,sine,cosine] | ["s",centre,radius] |
//         ["t",centre,axis,major,minor] | ["n",degree u,degree v,[knots u],[knots v],[points, u first],[weights] or 0]],"F":[[surface,1 or -1,[edge+1, minus: against it],...]]}
// with every point in the body's own place.  A tip of a cone has no loop here.
internal sealed partial class AcisBody
{
    private const int MostFaces = 12_000;

    // Null when a face or an edge is of a kind the editor does not calculate with.
    public string? Brep(out string? why)
    {
        why = null;
        var place = Placed();
        if (_entries[Body].Pointers.Select(At).All(e => e?.Name != "lump")) { why = "no lump"; return null; }
        var faces = new List<Entry>();
        var seen = new HashSet<Entry>();
        var queue = new Queue<Entry>();
        void Reach(Entry? e) { if (e != null && seen.Add(e)) queue.Enqueue(e); }
        Reach(_entries[Body]);
        while (queue.TryDequeue(out var entry))
        {
            if (entry.Name == "wire") { why = "wire"; return null; }
            if (entry.Name == "face") faces.Add(entry);
            if (faces.Count > MostFaces) { why = "too many faces"; return null; }
            foreach (var next in entry.Pointers.Select(At))
                if (next?.Name is "lump" or "shell" or "subshell" or "wire" or "face") Reach(next);
        }
        if (faces.Count == 0) { why = "no face"; return null; }

        var vertices = new Dictionary<Entry, int>();
        var points = new List<XYZ>();
        var edges = new Dictionary<Entry, int>();
        var E = new List<string>();
        var S = new List<string>();
        var F = new List<string>();
        int VertexOf(Entry v)
        {
            if (vertices.TryGetValue(v, out var known)) return known;
            var p = VertexPoint(v) ?? throw new InvalidDataException("vertex without a point");
            points.Add(p);
            return vertices[v] = points.Count - 1;
        }
        foreach (var face in faces)
        {
            var surface = Next(face, n => n.EndsWith("surface", StringComparison.Ordinal));
            if (surface == null) { why = "face without a surface"; return null; }
            int surfaceAt = face.Tokens.FindIndex(t => t.Kind == 'p' && ReferenceEquals(At((int)t.Number), surface));
            var flags = face.Tokens.Skip(surfaceAt + 1).Where(t => t.Kind == 'b').ToList();
            // A face with stone on both sides or on none is part of a sheet.
            if (flags.Count > 1 && flags[1].Number == 1) { why = "sheet"; return null; }
            int side = flags.Count > 0 && flags[0].Number == 1 ? -1 : 1;
            var v = surface.Values;
            string text;
            switch (surface.Name)
            {
                case "plane-surface" when v.Length >= 6: text = Join("p", v[..6]); break;
                case "sphere-surface" when v.Length >= 4 && v[3] != 0:
                    if (v[3] < 0) side = -side;
                    text = Join("s", new[] { v[0], v[1], v[2], Math.Abs(v[3]) }); break;
                case "torus-surface" when v.Length >= 8 && v[6] > -Math.Abs(v[7]) && v[7] != 0:
                    if (v[7] < 0) side = -side;
                    text = Join("t", new[] { v[0], v[1], v[2], v[3], v[4], v[5], v[6], Math.Abs(v[7]) }); break;
                case "cone-surface" when v.Length >= 10:
                {
                    var after = surface.Tokens.SkipWhile(t => t.Kind != 'b').Where(t => t.Kind == 'n').Select(t => t.Number).ToArray();
                    if (after.Length < 2 || Math.Abs(after[1]) < 1e-9) { why = "cone"; return null; }
                    double sine = after[0], cosine = after[1];
                    // The surface looks to the axis when the cosine is negative.
                    if (cosine < 0) { side = -side; cosine = -cosine; sine = -sine; }
                    if (Math.Abs(sine) < 1e-12) { sine = 0; cosine = 1; }
                    if (v[9] <= 0) { why = "cone"; return null; }
                    text = Join("c", v[..10].Append(sine).Append(cosine)); break;
                }
                case "spline-surface" when SurfaceSpline(surface) is { } sheet:
                {
                    // Turned over, it looks to its other side.
                    if (surface.Tokens.FirstOrDefault(t => t.Kind is 'b' or '{') is { Kind: 'b', Number: 1 }) side = -side;
                    text = $"[\"n\",{sheet.DegreeU},{sheet.DegreeV},[{List(sheet.KnotsU)}],[{List(sheet.KnotsV)}],[{Points(sheet.Points)}],{Weights(sheet.Points, sheet.Rational)}]"; break;
                }
                default: why = surface.Name; return null;
            }
            var loops = new List<string>();
            var known = new HashSet<Entry>();
            for (var loop = Next(face, n => n == "loop"); loop != null && known.Add(loop); loop = Next(loop, n => n == "loop"))
            {
                var row = new List<string>();
                var visited = new HashSet<Entry>();
                for (var coedge = Next(loop, n => n == "coedge"); coedge != null && visited.Add(coedge); coedge = Next(coedge, n => n == "coedge"))
                {
                    if (Next(coedge, n => n is "edge" or "tedge-edge") is not { } edge) { why = "side without an edge"; return null; }
                    int edgeAt = coedge.Tokens.FindIndex(t => t.Kind == 'p' && ReferenceEquals(At((int)t.Number), edge));
                    bool against = coedge.Tokens.Skip(edgeAt + 1).FirstOrDefault(t => t.Kind == 'b').Number == 1;
                    if (!edges.TryGetValue(edge, out var number))
                    {
                        var ends = edge.Pointers.Select(At).Where(e => e != null && e.Name.EndsWith("vertex", StringComparison.Ordinal)).Select(e => e!).ToList();
                        if (ends.Count == 0) { why = "edge without an end"; return null; }
                        var curve = Next(edge, n => n.EndsWith("curve", StringComparison.Ordinal));
                        int a = VertexOf(ends[0]), b = VertexOf(ends[^1]);
                        if (curve == null) { edges[edge] = -1; continue; } // the tip of a cone
                        int curveAt = edge.Tokens.FindIndex(t => t.Kind == 'p' && ReferenceEquals(At((int)t.Number), curve));
                        bool back = edge.Tokens.Skip(curveAt + 1).FirstOrDefault(t => t.Kind == 'b').Number == 1;
                        string line;
                        if (curve.Name == "straight-curve") line = $"[{a},{b}]";
                        else if (curve.Name == "ellipse-curve" && curve.Values is { Length: >= 10 } w)
                        {
                            XYZ c = Vector(w, 0), n = Vector(w, 3).Normalize(), major = Vector(w, 6);
                            double ratio = w[9];
                            if (ratio <= 0 || major.GetLength() < 1e-12) { why = "ellipse"; return null; }
                            if (back) n *= -1;
                            var minor = XYZ.Cross(n, major) * ratio;
                            if (ratio > 1) { (major, minor) = (minor, major * -1); ratio = 1 / ratio; }
                            if (Math.Abs(ratio - 1) < 1e-12) ratio = 1;
                            double Angle(XYZ p) { var q = p - c; return Math.Atan2(q.Dot(minor) / minor.Dot(minor), q.Dot(major) / major.Dot(major)); }
                            double from = Angle(points[a]), to = a == b ? from + 2 * Math.PI : from + Turn(Angle(points[b]) - from);
                            line = $"[{a},{b},{string.Join(',', new[] { c.X, c.Y, c.Z, n.X, n.Y, n.Z, major.X, major.Y, major.Z, ratio, from, to }.Select(Number))}]";
                        }
                        else if (curve.Name == "intcurve-curve" && CurveSpline(curve) is { } spline)
                        {
                            bool turned = curve.Tokens.FirstOrDefault(t => t.Kind is 'b' or '{') is { Kind: 'b', Number: 1 };
                            bool crossing = curve.Tokens.Any(t => t.Kind == 'w' && t.Text == "surfintcur");
                            line = $"[{a},{b},\"b\",{spline.Degree},[{List(spline.Knots)}],[{Points(spline.Points)}],{Weights(spline.Points, spline.Rational)},{(back != turned ? 1 : 0)},{(crossing ? 1 : 0)}]";
                        }
                        else { why = curve.Name; return null; }
                        E.Add(line);
                        edges[edge] = number = E.Count - 1;
                    }
                    if (number < 0) continue;
                    row.Add(against ? $"-{number + 1}" : $"{number + 1}");
                }
                if (row.Count > 0) loops.Add("[" + string.Join(',', row) + "]");
            }
            S.Add(text);
            F.Add($"[{S.Count - 1},{side}{string.Concat(loops.Select(l => "," + l))}]");
        }
        string all = "{\"m\":[" + string.Join(',', place.R.Append(place.T.X).Append(place.T.Y).Append(place.T.Z).Append(place.Scale).Select(Number)) + "],\"V\":["
                     + string.Join(',', points.SelectMany(p => new[] { p.X, p.Y, p.Z }).Select(Number)) + "],\"E\":[" + string.Join(',', E) + "],\"S\":[" + string.Join(',', S) + "],\"F\":[" + string.Join(',', F) + "]}";
        if (all.Contains("NaN", StringComparison.Ordinal) || all.Contains("Infinity", StringComparison.Ordinal)) { why = "numbers"; return null; }
        return all;

        static string List(IEnumerable<double> values) => string.Join(',', values.Select(Number));
        static string Points(IEnumerable<(XYZ P, double W)> points) => List(points.SelectMany(p => new[] { p.P.X, p.P.Y, p.P.Z }));
        static string Weights(IEnumerable<(XYZ P, double W)> points, bool rational) => rational ? "[" + List(points.Select(p => p.W)) + "]" : "0";
        static string Join(string kind, IEnumerable<double> values) => "[\"" + kind + "\"," + string.Join(',', values.Select(Number)) + "]";
    }
}
