using System.Buffers.Binary;
using System.Globalization;
using System.Text;
using CSMath;

namespace CblAcadSharpPoc;

// The ACIS data of a 3DSOLID, BODY or REGION, as SAT text or as SAB binary: enough of it
// to place the body somewhere else (its transform record) and to draw its edges.
internal sealed partial class AcisBody
{
    // 'n' number, 'p' reference to a record, 'b' logical, 'w' word or string, '{' and '}'.
    private readonly record struct Token(char Kind, double Number, string Text, int At, int End);

    private sealed class Entry
    {
        public string Name = string.Empty;
        public int At, End;
        public readonly List<Token> Tokens = new();
        public Token? LastPointer { get { for (int i = Tokens.Count - 1; i >= 0; i--) if (Tokens[i].Kind == 'p') return Tokens[i]; return null; } }
        public IEnumerable<int> Pointers => Tokens.Where(t => t.Kind == 'p').Select(t => (int)t.Number);
        // The numbers after the references that open the record.
        public double[] Values => Tokens.Skip(Tokens.FindLastIndex(t => t.Kind == 'p') + 1).TakeWhile(t => t.Kind == 'n').Select(t => t.Number).ToArray();
    }

    private readonly byte[] _data;
    private readonly bool _binary, _wide;
    private readonly int _countAt, _countEnd, _version;
    private readonly long _count;
    private readonly List<Entry> _entries = new();
    private readonly int _dataEnd;
    private readonly bool _history;
    // More than any real solid needs: a damaged file does not fill the memory.
    private const int MostPoints = 400_000;
    private readonly Dictionary<int, List<XYZ>?> _shared = new();

    public AcisBody(byte[] data)
    {
        _data = data;
        _binary = IsBinary(data);
        if (_binary)
        {
            _wide = data.AsSpan().StartsWith("ASM BinaryFile8"u8);
            int at = 15, size = _wide ? 8 : 4;
            _version = (int)Integer(at, size);
            _countAt = at + size; _countEnd = _countAt + size;
            _count = Integer(_countAt, size);
            at += 4 * size;
            for (int i = 0; i < 6; i++) at = ReadTag(at).End;
            (_dataEnd, _history) = ReadBinary(at);
        }
        else
        {
            int at = 0;
            var header = Line(ref at);
            var numbers = header.Text.Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries);
            if (numbers.Length < 2 || !int.TryParse(numbers[0], out _version) || !long.TryParse(numbers[1], out _count))
                throw new InvalidDataException("unknown ACIS data");
            _countAt = header.At + header.Text.IndexOf(numbers[1], header.Text.IndexOf(numbers[0], StringComparison.Ordinal) + numbers[0].Length, StringComparison.Ordinal);
            _countEnd = _countAt + numbers[1].Length;
            // Product, version and date; then the units and the tolerances.
            if (_version >= 200) { Line(ref at); Line(ref at); }
            (_dataEnd, _history) = ReadText(at);
        }
        if (Body < 0) throw new InvalidDataException("ACIS data without a body");
    }

    public static bool IsBinary(byte[] data) => data.AsSpan().StartsWith("ACIS BinaryFile"u8) || data.AsSpan().StartsWith("ASM BinaryFile"u8);

    private int Body => _entries.FindIndex(e => e.Name == "body");

    // ---- reading ----

    private (string Text, int At) Line(ref int at)
    {
        int from = at;
        while (at < _data.Length && _data[at] != '\n') at++;
        var text = Encoding.Latin1.GetString(_data, from, at - from);
        at = Math.Min(_data.Length, at + 1);
        return (text, from);
    }

    private long Integer(int at, int size) => size == 8
        ? BinaryPrimitives.ReadInt64LittleEndian(_data.AsSpan(at, 8))
        : BinaryPrimitives.ReadInt32LittleEndian(_data.AsSpan(at, 4));

    private double Double(int at) => BinaryPrimitives.ReadDoubleLittleEndian(_data.AsSpan(at, 8));

    private (byte Tag, int From, int End) ReadTag(int at)
    {
        byte tag = _data[at];
        int from = at + 1, word = _wide ? 8 : 4;
        int length = tag switch
        {
            1 or 2 => 1, 3 => 2, 5 => 4, 4 or 12 or 21 => word, 6 or 23 => 8, 10 or 11 or 15 or 16 or 17 => 0,
            19 or 20 => 24, 22 => 16,
            7 or 13 or 14 => 1 + _data[from],
            8 => 2 + BinaryPrimitives.ReadUInt16LittleEndian(_data.AsSpan(from, 2)),
            9 or 18 => checked(4 + (int)BinaryPrimitives.ReadUInt32LittleEndian(_data.AsSpan(from, 4))),
            _ => throw new InvalidDataException($"unknown ACIS tag {tag}"),
        };
        if (from + length > _data.Length) throw new InvalidDataException("ACIS data ends early");
        return (tag, from, from + length);
    }

    private (int End, bool History) ReadBinary(int at)
    {
        while (at < _data.Length)
        {
            var entry = new Entry { At = at };
            var name = new List<string>();
            while (at < _data.Length)
            {
                var (tag, from, end) = ReadTag(at);
                if (tag is 13 or 14 && entry.Tokens.Count == 0 && !name.Contains(string.Empty))
                {
                    name.Add(Encoding.Latin1.GetString(_data, from + 1, end - from - 1));
                    // The last part of a name; more of these are values.
                    if (tag == 13) { entry.Name = string.Join('-', name); name.Add(string.Empty); }
                    at = end;
                    if (tag == 13 && (entry.Name.StartsWith("End-of-", StringComparison.Ordinal) || entry.Name.StartsWith("Begin-of-", StringComparison.Ordinal)))
                        return (entry.At, entry.Name.StartsWith("Begin", StringComparison.Ordinal));
                    continue;
                }
                at = end;
                if (tag == 17) break;
                switch (tag)
                {
                    case 4 or 21: entry.Tokens.Add(new('n', Integer(from, _wide ? 8 : 4), string.Empty, from - 1, end)); break;
                    case 23: entry.Tokens.Add(new('n', Integer(from, 8), string.Empty, from - 1, end)); break;
                    case 12: entry.Tokens.Add(new('p', Integer(from, _wide ? 8 : 4), string.Empty, from - 1, end)); break;
                    case 6: entry.Tokens.Add(new('n', Double(from), string.Empty, from - 1, end)); break;
                    case 19 or 20 or 22:
                        for (int i = from; i < end; i += 8) entry.Tokens.Add(new('n', Double(i), string.Empty, i, i + 8));
                        break;
                    case 10 or 11: entry.Tokens.Add(new('b', tag == 10 ? 1 : 0, string.Empty, from - 1, end)); break;
                    case 15: entry.Tokens.Add(new('{', 0, string.Empty, from - 1, end)); break;
                    case 16: entry.Tokens.Add(new('}', 0, string.Empty, from - 1, end)); break;
                    case 7 or 13 or 14: entry.Tokens.Add(new('w', 0, Encoding.Latin1.GetString(_data, from + 1, end - from - 1), from - 1, end)); break;
                    case 8: entry.Tokens.Add(new('w', 0, Encoding.Latin1.GetString(_data, from + 2, end - from - 2), from - 1, end)); break;
                    case 9 or 18: entry.Tokens.Add(new('w', 0, Encoding.Latin1.GetString(_data, from + 4, end - from - 4), from - 1, end)); break;
                }
            }
            entry.End = at;
            _entries.Add(entry);
        }
        return (at, false);
    }

    private (int End, bool History) ReadText(int at)
    {
        Entry? entry = null;
        while (at < _data.Length)
        {
            if (_data[at] <= ' ') { at++; continue; }
            int from = at;
            while (at < _data.Length && _data[at] > ' ') at++;
            var word = Encoding.Latin1.GetString(_data, from, at - from);
            if (entry == null)
            {
                // Records may carry their own number.
                if (word.Length > 1 && word[0] == '-' && word.Skip(1).All(char.IsAsciiDigit)) continue;
                if (word.StartsWith("End-of-", StringComparison.Ordinal) || word.StartsWith("Begin-of-", StringComparison.Ordinal))
                    return (from, word[0] == 'B');
                entry = new Entry { At = from, Name = word };
                continue;
            }
            if (word == "#") { entry.End = at; _entries.Add(entry); entry = null; continue; }
            if (word[0] == '@' && int.TryParse(word.AsSpan(1), out var length) && length >= 0 && at + 1 + length <= _data.Length)
            {
                entry.Tokens.Add(new('w', 0, Encoding.Latin1.GetString(_data, at + 1, length), from, at + 1 + length));
                at += 1 + length;
            }
            else if (word[0] == '$' && long.TryParse(word.AsSpan(1), out var pointer)) entry.Tokens.Add(new('p', pointer, word, from, at));
            else if (word is "{" or "}") entry.Tokens.Add(new(word[0], 0, word, from, at));
            else if (word is "forward" or "I" or "single" or "forward_v") entry.Tokens.Add(new('b', 0, word, from, at));
            else if (word is "reversed" or "F" or "double" or "reversed_v") entry.Tokens.Add(new('b', 1, word, from, at));
            else if (double.TryParse(word, NumberStyles.Float, CultureInfo.InvariantCulture, out var number)) entry.Tokens.Add(new('n', number, word, from, at));
            else entry.Tokens.Add(new('w', 0, word, from, at));
        }
        return (_data.Length, false);
    }

    private Entry? At(int index) => index >= 0 && index < _entries.Count ? _entries[index] : null;
    private Entry? Next(Entry entry, Func<string, bool> name) => entry.Pointers.Select(At).FirstOrDefault(e => e != null && name(e.Name));

    // ---- the place of the body: p' = p · R · scale + T (row vectors) ----

    private readonly record struct Place(double[] R, XYZ T, double Scale)
    {
        public static Place None => new(new double[] { 1, 0, 0, 0, 1, 0, 0, 0, 1 }, XYZ.Zero, 1);
        public XYZ Point(XYZ p) => new(
            (p.X * R[0] + p.Y * R[3] + p.Z * R[6]) * Scale + T.X,
            (p.X * R[1] + p.Y * R[4] + p.Z * R[7]) * Scale + T.Y,
            (p.X * R[2] + p.Y * R[5] + p.Z * R[8]) * Scale + T.Z);
        public double Determinant => R[0] * (R[4] * R[8] - R[5] * R[7]) - R[1] * (R[3] * R[8] - R[5] * R[6]) + R[2] * (R[3] * R[7] - R[4] * R[6]);
    }

    private Entry? TransformEntry
    {
        get
        {
            var pointer = _entries[Body].LastPointer ?? throw new InvalidDataException("ACIS body without references");
            var entry = At((int)pointer.Number);
            return entry?.Name == "transform" ? entry : null;
        }
    }

    // Its numbers, written one by one or together as one string (SAB), and the token they
    // start with: the record may carry its own number before them.
    private static (double[] Numbers, bool Literal, int First) TransformNumbers(Entry entry)
    {
        int literal = entry.Tokens.FindIndex(t => t.Kind == 'w' && t.Text.Contains(' '));
        if (literal >= 0)
            return (entry.Tokens[literal].Text.Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries)
                .TakeWhile(w => double.TryParse(w, NumberStyles.Float, CultureInfo.InvariantCulture, out _))
                .Select(w => double.Parse(w, NumberStyles.Float, CultureInfo.InvariantCulture)).ToArray(), true, literal);
        int from = entry.Tokens.FindLastIndex(t => t.Kind == 'p') + 1, count = entry.Tokens.Skip(from).TakeWhile(t => t.Kind == 'n').Count();
        if (count < 13) throw new InvalidDataException("unknown ACIS transform");
        int first = from + count - 13;
        return (entry.Tokens.Skip(first).Take(13).Select(t => t.Number).ToArray(), false, first);
    }

    private Place Placed()
    {
        if (TransformEntry is not { } entry) return Place.None;
        var (v, _, _) = TransformNumbers(entry);
        if (v.Length < 12) throw new InvalidDataException("unknown ACIS transform");
        return new Place(v[..9], new XYZ(v[9], v[10], v[11]), v.Length > 12 && v[12] > 0 ? v[12] : 1);
    }

    // The data with the body turned, scaled, mirrored and moved in plan by
    // x' = a·x + c·y + e, y' = b·x + d·y + f; its heights scale along.
    public byte[] Transformed(double a, double b, double c, double d, double e, double f, double dz = 0)
    {
        double s = Math.Sqrt(Math.Abs(a * d - b * c));
        if (!(s > 0)) throw new InvalidDataException("invalid transform");
        var old = Placed();
        // Q: the plan turn (or mirror) as rows of x, y and z.
        double[] q = { a / s, b / s, 0, c / s, d / s, 0, 0, 0, 1 }, r = new double[9];
        for (int i = 0; i < 3; i++)
            for (int j = 0; j < 3; j++)
                r[i * 3 + j] = old.R[i * 3] * q[j] + old.R[i * 3 + 1] * q[3 + j] + old.R[i * 3 + 2] * q[6 + j];
        var t = new XYZ(a * old.T.X + c * old.T.Y + e, b * old.T.X + d * old.T.Y + f, s * old.T.Z + dz);
        return Write(new Place(r, t, Math.Abs(old.Scale * s - 1) < 1e-12 ? 1 : old.Scale * s));
    }

    private static string Number(double v)
    {
        if (Math.Abs(v) < 1e-15) return "0";
        var text = v.ToString("R", CultureInfo.InvariantCulture);
        return text.Contains('E') ? v.ToString("0.0###############E+000", CultureInfo.InvariantCulture).Replace('E', 'e') : text;
    }

    private byte[] Write(Place place)
    {
        bool turned = place.R.Where((v, i) => Math.Abs(v - (i % 4 == 0 ? 1 : 0)) > 1e-12).Any(), mirrored = place.Determinant < 0;
        var text = string.Join(' ', place.R.Append(place.T.X).Append(place.T.Y).Append(place.T.Z).Append(place.Scale).Select(Number))
                   + (turned ? " rotate" : " no_rotate") + (mirrored ? " reflect" : " no_reflect") + " no_shear ";
        if (TransformEntry is { } entry)
        {
            var (_, literal, first) = TransformNumbers(entry);
            if (_binary && !literal) return Overwrite(entry, first, place, turned, mirrored);
            return Splice((entry.Tokens[first].At, entry.End - 1, _binary ? Literal(text) : Encoding.ASCII.GetBytes(text)));
        }
        if (_history) throw new NotSupportedException("Transform is not supported for a solid with history");
        // A body in its own place has no transform record: it gets one, the last record.
        var body = _entries[Body];
        var pointer = body.LastPointer!.Value;
        int index = _entries.Count;
        // A record opens with its attributes, and from ACIS 7 with a number.
        bool numbered = body.Tokens.Count > 1 && body.Tokens[1].Kind == 'n';
        if (!_binary)
        {
            var record = "transform $-1 " + (numbered ? "-1 " : string.Empty) + text + "#" + (Array.IndexOf(_data, (byte)'\r') >= 0 ? "\r\n" : "\n");
            var edits = new List<(int, int, byte[])> { (pointer.At, pointer.End, Encoding.ASCII.GetBytes("$" + index)), (_dataEnd, _dataEnd, Encoding.ASCII.GetBytes(record)) };
            if (_count > 0) edits.Insert(0, (_countAt, _countEnd, Encoding.ASCII.GetBytes((_count + 1).ToString(CultureInfo.InvariantCulture))));
            return Splice(edits.ToArray());
        }
        var bytes = new List<byte> { 13, 9 };
        bytes.AddRange("transform"u8.ToArray());
        bytes.Add(12); bytes.AddRange(Word(-1));
        if (numbered) { bytes.Add(4); bytes.AddRange(Word(-1)); }
        bytes.AddRange(Literal(text)); bytes.Add(17);
        var changes = new List<(int, int, byte[])> { (pointer.At + 1, pointer.End, Word(index)), (_dataEnd, _dataEnd, bytes.ToArray()) };
        if (_count > 0) changes.Insert(0, (_countAt, _countEnd, Word(_count + 1)));
        return Splice(changes.ToArray());
    }

    // A binary transform written number by number keeps its form.
    private byte[] Overwrite(Entry entry, int first, Place place, bool turned, bool mirrored)
    {
        var data = (byte[])_data.Clone();
        var numbers = entry.Tokens.Skip(first).ToList();
        var values = place.R.Append(place.T.X).Append(place.T.Y).Append(place.T.Z).Append(place.Scale).ToArray();
        for (int i = 0; i < 13; i++) BinaryPrimitives.WriteDoubleLittleEndian(data.AsSpan(numbers[i].End - 8), values[i]);
        var flags = numbers.Skip(13).Where(t => t.Kind == 'b').ToList();
        if (flags.Count > 0) data[flags[0].At] = (byte)(turned ? 10 : 11);
        if (flags.Count > 1) data[flags[1].At] = (byte)(mirrored ? 10 : 11);
        return data;
    }

    private byte[] Word(long value)
    {
        var bytes = new byte[_wide ? 8 : 4];
        if (_wide) BinaryPrimitives.WriteInt64LittleEndian(bytes, value); else BinaryPrimitives.WriteInt32LittleEndian(bytes, (int)value);
        return bytes;
    }

    private static byte[] Literal(string text)
    {
        var bytes = new byte[5 + text.Length];
        bytes[0] = 18;
        BinaryPrimitives.WriteInt32LittleEndian(bytes.AsSpan(1), text.Length);
        Encoding.ASCII.GetBytes(text, bytes.AsSpan(5));
        return bytes;
    }

    // The data with some ranges replaced, given in their order.
    private byte[] Splice(params (int From, int To, byte[] With)[] edits)
    {
        using var stream = new MemoryStream();
        int at = 0;
        foreach (var (from, to, with) in edits) { stream.Write(_data, at, from - at); stream.Write(with); at = to; }
        stream.Write(_data, at, _data.Length - at);
        return stream.ToArray();
    }

    // ---- drawing ----

    // The edges of the body as lines through points, with the outlines of its round faces.
    public List<List<XYZ>> Lines() => Lines(null).Select(line => line.Points).ToList();

    // For pictures from the side: the edges (View -1) and, for each direction the body is
    // looked at from, the outlines its round faces have there; with no direction the lines
    // that run along those faces.
    public List<(int View, List<XYZ> Points)> Lines(IReadOnlyList<XYZ>? views)
    {
        var place = Placed();
        var lines = new List<(int View, List<XYZ> Points)>();
        var seen = new HashSet<Entry>();
        var queue = new Queue<Entry>();
        void Reach(Entry? e) { if (e != null && seen.Add(e)) queue.Enqueue(e); }
        Reach(_entries[Body]);
        var edges = new Dictionary<Entry, List<XYZ>?>();
        int points = 0;
        while (queue.TryDequeue(out var entry))
        {
            if (entry.Name == "edge")
            {
                var line = edges[entry] = EdgePoints(entry);
                if ((points += line?.Count ?? 0) > MostPoints) throw new InvalidDataException("too many points");
                continue;
            }
            foreach (var next in entry.Pointers.Select(At))
                if (next?.Name is "lump" or "shell" or "subshell" or "wire" or "face" or "loop" or "coedge" or "edge") Reach(next);
        }
        // A direction, seen from the body.
        XYZ Own(XYZ d) => new XYZ(place.R[0] * d.X + place.R[1] * d.Y + place.R[2] * d.Z, place.R[3] * d.X + place.R[4] * d.Y + place.R[5] * d.Z, place.R[6] * d.X + place.R[7] * d.Y + place.R[8] * d.Z).Normalize();
        var soft = SoftEdges(seen);
        foreach (var (edge, line) in edges)
        {
            if (line is not { Count: > 1 }) continue;
            if (!soft.TryGetValue(edge, out var sides)) { lines.Add((-1, line)); continue; }
            bool Turns(XYZ from) => sides.A.Dot(from) > 0 != sides.B.Dot(from) > 0;
            if (views is { Count: > 0 }) { for (int i = 0; i < views.Count; i++) if (Turns(Own(views[i]))) lines.Add((i, line)); }
            else if (Turns(Own(XYZ.AxisZ))) lines.Add((-1, line));
        }
        foreach (var face in seen.Where(e => e.Name == "face"))
        {
            if (views == null || views.Count == 0) lines.AddRange(FaceLines(face, edges, Own(XYZ.AxisZ), views != null).Select(line => (-1, line)));
            else for (int i = 0; i < views.Count; i++) lines.AddRange(FaceLines(face, edges, Own(views[i]), false).Select(line => (i, line)));
        }
        return lines.Select(line => (line.View, line.Points.Select(place.Point).ToList())).ToList();
    }

    // Edges where two flat faces meet almost straight, in a body with many of them: a round
    // face in facets.  Only its outline is drawn.
    private Dictionary<Entry, (XYZ A, XYZ B)> SoftEdges(HashSet<Entry> seen)
    {
        var result = new Dictionary<Entry, (XYZ A, XYZ B)>();
        var faces = seen.Where(e => e.Name == "face").ToList();
        if (faces.Count <= 40) return result;
        var sides = new Dictionary<Entry, List<XYZ>>();
        foreach (var face in faces)
        {
            var surface = Next(face, n => n.EndsWith("surface", StringComparison.Ordinal));
            if (surface?.Name != "plane-surface" || surface.Values is not { Length: >= 6 } v) continue;
            int at = face.Tokens.FindIndex(t => t.Kind == 'p' && ReferenceEquals(At((int)t.Number), surface));
            var normal = Vector(v, 3).Normalize() * (face.Tokens.Skip(at + 1).FirstOrDefault(t => t.Kind == 'b').Number == 1 ? -1 : 1);
            foreach (var edge in FaceEdges(face)) { if (!sides.TryGetValue(edge, out var list)) sides[edge] = list = new(); list.Add(normal); }
        }
        foreach (var (edge, list) in sides)
            if (list.Count == 2 && list[0].Dot(list[1]) > 0.975) result[edge] = (list[0], list[1]);
        return result;
    }

    private static XYZ Vector(double[] v, int at) => new(v[at], v[at + 1], v[at + 2]);

    private XYZ? VertexPoint(Entry vertex)
    {
        var point = Next(vertex, n => n == "point");
        if (point == null) return null;
        var v = point.Values;
        return v.Length < 3 ? null : Vector(v, v.Length - 3);
    }

    private List<XYZ>? EdgePoints(Entry edge)
    {
        var ends = edge.Pointers.Select(At).Where(e => e?.Name == "vertex").Select(e => VertexPoint(e!)).Where(p => p.HasValue).Select(p => p!.Value).ToList();
        if (ends.Count == 0) return null;
        XYZ from = ends[0], to = ends[^1];
        var curve = Next(edge, n => n.EndsWith("curve", StringComparison.Ordinal));
        if (curve == null) return null;
        // The logical after the curve: the edge runs against it.
        int curveAt = edge.Tokens.FindIndex(t => t.Kind == 'p' && ReferenceEquals(At((int)t.Number), curve));
        bool reversed = edge.Tokens.Skip(curveAt + 1).FirstOrDefault(t => t.Kind == 'b').Number == 1;
        bool closed = ends.Count == 1 || from.DistanceFrom(to) < 1e-9 * (1 + from.GetLength());
        if (curve.Name == "straight-curve") return new() { from, to };
        if (curve.Name == "ellipse-curve")
        {
            var v = curve.Values;
            if (v.Length < 10) return new() { from, to };
            XYZ c = Vector(v, 0), n = Vector(v, 3), major = Vector(v, 6), minor = XYZ.Cross(n.Normalize(), major) * v[9];
            double Angle(XYZ p) { var q = p - c; return Math.Atan2(q.Dot(minor) / minor.Dot(minor), q.Dot(major) / major.Dot(major)); }
            double start = Angle(from), span = closed ? 2 * Math.PI : Turn(Angle(to) - start);
            if (!closed && reversed) span -= 2 * Math.PI;
            int count = Math.Max(4, (int)Math.Ceiling(Math.Abs(span) / (2 * Math.PI) * 72));
            return Enumerable.Range(0, count + 1).Select(i => start + span * i / count).Select(t => c + major * Math.Cos(t) + minor * Math.Sin(t)).ToList();
        }
        // Any other curve carries a spline: its points between the ends of the edge.
        var spline = SplinePoints(curve);
        if (spline == null) return new() { from, to };
        if (closed) return spline;
        int Nearest(XYZ p) => Enumerable.Range(0, spline.Count).MinBy(i => spline[i].DistanceFrom(p));
        int a = Nearest(from), b = Nearest(to);
        var part = a <= b ? spline.GetRange(a, b - a + 1) : Enumerable.Reverse(spline.GetRange(b, a - b + 1)).ToList();
        part[0] = from; if (part.Count > 1) part[^1] = to; else part.Add(to);
        return part;
    }

    private static double Turn(double angle) { angle %= 2 * Math.PI; return angle <= 1e-12 ? angle + 2 * Math.PI : angle; }

    // Points of the first spline of a curve record, or of the one it refers to.
    private List<XYZ>? SplinePoints(Entry curve)
    {
        if (!curve.Tokens.Any(t => t.Kind == 'w' && t.Text is "nubs" or "nurbs")) return SharedSpline(curve);
        if (CurveSpline(curve) is not { } spline) return null;
        var (degree, knots, points, _) = spline;
        var result = new List<XYZ>();
        for (int span = degree; span < knots.Count - degree - 1; span++)
        {
            double u0 = knots[span], u1 = knots[span + 1];
            if (u1 - u0 < 1e-14) continue;
            const int steps = 12;
            for (int k = result.Count == 0 ? 0 : 1; k <= steps; k++) result.Add(DeBoor(degree, knots, points, span, u0 + (u1 - u0) * k / steps));
        }
        return result.Count > 1 ? result : null;
    }

    private sealed record Spline(int Degree, List<double> Knots, List<(XYZ P, double W)> Points, bool Rational);
    private sealed record Sheet(int DegreeU, int DegreeV, List<double> KnotsU, List<double> KnotsV, List<(XYZ P, double W)> Points, bool Rational);

    // The first spline of a curve ("nubs" or "nurbs": degree, closure, knots with multiplicities,
    // control points), its own or the one it refers to.
    private Spline? CurveSpline(Entry curve)
    {
        var tokens = curve.Tokens;
        int at = tokens.FindIndex(t => t.Kind == 'w' && t.Text is "nubs" or "nurbs");
        if (at < 0) return Shared(curve) is { } other && other.Tokens.Any(t => t.Text is "nubs" or "nurbs") ? CurveSpline(other) : null;
        bool rational = tokens[at].Text == "nurbs";
        int i = at + 1;
        double Read() => i < tokens.Count && tokens[i].Kind is 'n' or 'b' ? tokens[i++].Number : throw new InvalidDataException("unknown ACIS spline");
        try
        {
            int degree = (int)Read();
            i++; // open, closed or periodic
            int count = (int)Read();
            if (degree is < 1 or > 25 || count is < 2 or > 100000) return null;
            if (Knots(Read, count) is not { } knots) return null;
            var points = new List<(XYZ P, double W)>();
            for (int k = 0; k < knots.Count - degree - 1; k++)
            {
                var p = new XYZ(Read(), Read(), Read());
                points.Add((p, rational ? Read() : 1));
            }
            return points.Count > degree ? new(degree, knots, points, rational) : null;
        }
        catch (InvalidDataException) { return null; }
    }

    private static List<double>? Knots(Func<double> read, int count)
    {
        var knots = new List<double>();
        for (int k = 0; k < count; k++)
        {
            double value = read(); int times = (int)read();
            // The end knots are written one short.
            if (k == 0 || k == count - 1) times++;
            if (times is < 0 or > 30 || knots.Count > 0 && value < knots[^1]) return null;
            for (int m = 0; m < times; m++) knots.Add(value);
        }
        return knots;
    }

    // The spline a free surface is kept as beside its recipe ("full nubs": two degrees, two
    // closures, two singularities, two counts, knots along u and v, control points, u first).
    private Sheet? SurfaceSpline(Entry surface, int steps = 0)
    {
        var tokens = surface.Tokens;
        int depth = 0;
        for (int at = 0; at < tokens.Count; at++)
        {
            if (tokens[at].Kind == '{') depth++;
            else if (tokens[at].Kind == '}') depth--;
            else if (depth == 1 && tokens[at].Kind == 'w' && tokens[at].Text is "nubs" or "nurbs" && ReadSheet(tokens, at) is { } sheet) return sheet;
        }
        // One definition leads to the next; a broken file may lead round in a ring.
        return steps < 20 && Shared(surface) is { } other ? SurfaceSpline(other, steps + 1) : null;
    }

    private static Sheet? ReadSheet(List<Token> tokens, int at)
    {
        bool rational = tokens[at].Text == "nurbs";
        int i = at + 1;
        double Read() => i < tokens.Count && tokens[i].Kind == 'n' ? tokens[i++].Number : throw new InvalidDataException("no ACIS spline surface");
        int Whole(int least, int most) => Read() is var v && v == Math.Floor(v) && v >= least && v <= most ? (int)v : throw new InvalidDataException("no ACIS spline surface");
        try
        {
            int du = Whole(1, 25), dv = Whole(1, 25);
            i += rational ? 5 : 4; // where the weights run, closures and singularities
            int nu = Whole(2, 5000), nv = Whole(2, 5000);
            if (Knots(Read, nu) is not { } ku || Knots(Read, nv) is not { } kv) return null;
            int across = ku.Count - du - 1, along = kv.Count - dv - 1;
            if (across <= du || along <= dv || (long)across * along > 200_000) return null;
            var points = new List<(XYZ P, double W)>(across * along);
            for (int k = 0; k < across * along; k++)
            {
                var p = new XYZ(Read(), Read(), Read());
                points.Add((p, rational ? Read() : 1));
            }
            return new(du, dv, ku, kv, points, rational);
        }
        catch (InvalidDataException) { return null; }
    }

    // "{ ref 3 }": the third shared definition ("{ exactcur ...") of the file, from 0.
    private int Wanted(Entry entry)
    {
        int at = entry.Tokens.FindIndex(t => t.Kind == 'w' && t.Text == "ref");
        return at < 0 || at + 1 >= entry.Tokens.Count || entry.Tokens[at + 1].Kind != 'n' ? -1 : (int)entry.Tokens[at + 1].Number;
    }

    private List<XYZ>? SharedSpline(Entry curve)
    {
        int wanted = Wanted(curve);
        if (wanted < 0) return null;
        if (!_shared.TryGetValue(wanted, out var spline)) _shared[wanted] = spline = Shared(curve) is { } part && part.Tokens.Any(t => t.Text is "nubs" or "nurbs") ? SplinePoints(part) : null;
        return spline;
    }

    private List<(Entry Entry, int At)>? _definitions;
    private Entry? Shared(Entry entry)
    {
        int wanted = Wanted(entry);
        if (_definitions == null)
        {
            _definitions = new();
            foreach (var e in _entries)
                for (int i = 0; i + 1 < e.Tokens.Count; i++)
                    if (e.Tokens[i].Kind == '{' && e.Tokens[i + 1].Text != "ref") _definitions.Add((e, i));
        }
        if (wanted < 0 || wanted >= _definitions.Count) return null;
        var (home, at) = _definitions[wanted];
        var part = new Entry();
        int depth = 0;
        for (int k = at; k < home.Tokens.Count; k++)
        {
            part.Tokens.Add(home.Tokens[k]);
            if (home.Tokens[k].Kind == '{') depth++; else if (home.Tokens[k].Kind == '}' && --depth == 0) break;
        }
        // A definition that only refers to others has no spline of its own.
        return part.Tokens.Any(t => t.Text is "nubs" or "nurbs") ? part : null;
    }

    private static XYZ DeBoor(int degree, List<double> knots, List<(XYZ P, double W)> points, int span, double u)
    {
        var d = new (XYZ P, double W)[degree + 1];
        for (int j = 0; j <= degree; j++) { var (p, w) = points[span - degree + j]; d[j] = (p * w, w); }
        for (int r = 1; r <= degree; r++)
            for (int j = degree; j >= r; j--)
            {
                double from = knots[span - degree + j], to = knots[span + 1 + j - r], t = to - from < 1e-14 ? 0 : (u - from) / (to - from);
                d[j] = (d[j - 1].P * (1 - t) + d[j].P * t, d[j - 1].W * (1 - t) + d[j].W * t);
            }
        return d[degree].P / d[degree].W;
    }

    // A round face shows more than its edges: the outline of a ball, a ring, a pipe or a cone.
    private IEnumerable<List<XYZ>> FaceLines(Entry face, Dictionary<Entry, List<XYZ>?> edges, XYZ up, bool along)
    {
        var surface = Next(face, n => n.EndsWith("surface", StringComparison.Ordinal));
        if (surface == null || surface.Name is not ("sphere-surface" or "torus-surface" or "cone-surface")) yield break;
        var v = surface.Values;
        var bounds = FaceEdges(face).Select(e => edges.GetValueOrDefault(e)).Where(p => p is { Count: > 1 }).Select(p => p!).ToList();
        // up: where it is seen from; along: from anywhere, with lines along the face.
        if (surface.Name == "sphere-surface")
        {
            if (v.Length < 4 || bounds.Count > 0) yield break;
            XYZ c = Vector(v, 0), x = Across(up), y = XYZ.Cross(up, x);
            double r = Math.Abs(v[3]);
            yield return Ring(c, x * r, y * r);
            yield return Ring(c, x * r, up * r);
            yield return Ring(c, y * r, up * r);
        }
        else if (surface.Name == "torus-surface")
        {
            if (v.Length < 8 || bounds.Count > 0) yield break;
            XYZ c = Vector(v, 0), n = Vector(v, 3).Normalize(), x = Across(n), y = XYZ.Cross(n, x);
            double major = v[6], minor = Math.Abs(v[7]);
            if (major + minor > 0) yield return Ring(c, x * (major + minor), y * (major + minor));
            if (major - minor > 0) yield return Ring(c, x * (major - minor), y * (major - minor));
            yield return Ring(c + n * minor, x * major, y * major);
            foreach (var side in new[] { x, y, x * -1, y * -1 }) yield return Ring(c + side * major, side * minor, n * minor);
        }
        else
        {
            if (v.Length < 10 || bounds.Count == 0) yield break;
            XYZ c = Vector(v, 0), n = Vector(v, 3).Normalize(), major = Vector(v, 6), minor = XYZ.Cross(n, major) * v[9];
            // sine and cosine of the cone's half angle follow the two bounds of its base ellipse
            var after = surface.Tokens.SkipWhile(t => t.Kind != 'b').Where(t => t.Kind == 'n').Select(t => t.Number).ToArray();
            double sine = after.Length > 1 ? after[0] : 0, cosine = after.Length > 1 ? after[1] : 1, length = major.GetLength();
            if (length < 1e-12 || Math.Abs(cosine) < 1e-9) yield break;
            double grow = sine / cosine / length;
            XYZ On(double u, double h) => c + n * h + (major * Math.Cos(u) + minor * Math.Sin(u)) * (1 + h * grow);
            var angles = new List<double>();
            if (along || Math.Abs(sine) > 1e-9) angles.AddRange(new[] { 0, Math.PI / 2, Math.PI, 3 * Math.PI / 2 });
            else if (Math.Abs(n.Dot(up)) < 1 - 1e-9)
            {
                // Where a pipe turns away from the view from above.
                XYZ side = XYZ.Cross(n, up);
                double u = Math.Atan2(side.Dot(minor) / minor.Dot(minor) * minor.GetLength(), side.Dot(major) / major.Dot(major) * length);
                angles.Add(u); angles.Add(u + Math.PI);
            }
            foreach (var angle in angles)
            {
                var heights = new List<double>();
                foreach (var line in bounds)
                {
                    (double U, double H) Of(XYZ p)
                    {
                        var q = p - c; double h = q.Dot(n), wide = 1 + h * grow;
                        return (Math.Abs(wide) < 1e-9 ? double.NaN : Math.Atan2(q.Dot(minor) / minor.Dot(minor) / wide, q.Dot(major) / major.Dot(major) / wide), h);
                    }
                    var last = Of(line[0]);
                    for (int i = 1; i < line.Count; i++)
                    {
                        var next = Of(line[i]);
                        double step = Math.IEEERemainder(next.U - last.U, 2 * Math.PI), to = Math.IEEERemainder(angle - last.U, 2 * Math.PI);
                        if (Math.Abs(step) > 1e-12 && to / step is >= 0 and < 1) heights.Add(last.H + (next.H - last.H) * to / step);
                        last = next;
                    }
                }
                heights.Sort();
                if (heights.Count % 2 == 1 && Math.Abs(sine) > 1e-9) { heights.Add(-1 / grow); heights.Sort(); }
                for (int i = 0; i + 1 < heights.Count; i += 2)
                    if (heights[i + 1] - heights[i] > 1e-9) yield return new() { On(angle, heights[i]), On(angle, heights[i + 1]) };
            }
        }
    }

    private IEnumerable<Entry> FaceEdges(Entry face)
    {
        var loops = new HashSet<Entry>();
        for (var loop = Next(face, n => n == "loop"); loop != null && loops.Add(loop); loop = Next(loop, n => n == "loop"))
        {
            var first = Next(loop, n => n == "coedge");
            var visited = new HashSet<Entry>();
            for (var coedge = first; coedge != null && visited.Add(coedge); coedge = Next(coedge, n => n == "coedge"))
                if (Next(coedge, n => n == "edge") is { } edge) yield return edge;
        }
    }

    private static XYZ Across(XYZ n) => (Math.Abs(n.X) < 0.9 ? XYZ.Cross(n, XYZ.AxisX) : XYZ.Cross(n, XYZ.AxisY)).Normalize();
    private static List<XYZ> Ring(XYZ c, XYZ x, XYZ y) => Enumerable.Range(0, 73).Select(i => i * Math.PI / 36).Select(t => c + x * Math.Cos(t) + y * Math.Sin(t)).ToList();
}
