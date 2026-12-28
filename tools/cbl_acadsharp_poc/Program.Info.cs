using System.Globalization;
using System.Text;
using System.Text.Json;
using ACadSharp;
using ACadSharp.Entities;
using ACadSharp.Tables;
using ACadSharp.XData;

namespace CblAcadSharpPoc;

// What the user writes on an object in the editor -- its part of the building, name, material ... --
// stays with it in the drawing as extended data: for each field { name, value }.
internal static partial class Program
{
    private const string InfoAppId = "CBL_INFO";
    private const int MostInfoFields = 40, MostInfoName = 30, MostInfoLetters = 4000;

    // "info": [[name, value], ...] in an op; an empty list takes away what was written.
    private static void ApplyInfo(CadDocument document, Entity entity, JsonElement op)
    {
        if (!op.TryGetProperty("info", out var info)) return;
        if (info.ValueKind != JsonValueKind.Array || info.GetArrayLength() > MostInfoFields) throw new InvalidDataException("invalid info");
        var fields = new List<(string Name, string Value)>();
        int letters = 0;
        foreach (var field in info.EnumerateArray())
        {
            if (field.ValueKind != JsonValueKind.Array || field.GetArrayLength() != 2 || field[0].ValueKind != JsonValueKind.String || field[1].ValueKind != JsonValueKind.String)
                throw new InvalidDataException("invalid info");
            string name = OneLine(field[0].GetString()!), value = OneLine(field[1].GetString()!);
            if (name.Length is 0 or > MostInfoName) throw new InvalidDataException("invalid info name");
            if ((letters += name.Length + value.Length) > MostInfoLetters) throw new InvalidDataException("info too long");
            fields.Add((name, value));
        }
        var records = new List<ExtendedDataRecord>();
        foreach (var (name, value) in fields)
        {
            records.Add(ExtendedDataControlString.Open);
            records.Add(new ExtendedDataString(Escaped(name)));
            foreach (var piece in Pieces(Escaped(value))) records.Add(new ExtendedDataString(piece));
            records.Add(ExtendedDataControlString.Close);
        }
        PutInfo(document, entity, records);
    }

    // Extended data has no line breaks.
    private static string OneLine(string text) => new string(text.Select(c => char.IsControl(c) ? ' ' : c).ToArray()).Trim();

    // Extended data of older drawings knows only the letters of a code page: others, such as a long dash,
    // are written as AutoCAD writes them in texts, \U+2014.
    private static string Escaped(string text)
    {
        Encoding.RegisterProvider(CodePagesEncodingProvider.Instance);
        var korean = Encoding.GetEncoding(949);
        var result = new StringBuilder();
        for (int i = 0; i < text.Length; i++)
        {
            char c = text[i];
            bool code = c == '\\' && string.CompareOrdinal(text, i, "\\U+", 0, 3) == 0;
            if (!code && (c < 128 || !char.IsSurrogate(c) && korean.GetString(korean.GetBytes(c.ToString())) == c.ToString())) result.Append(c);
            else result.Append("\\U+").Append(((int)c).ToString("X4", CultureInfo.InvariantCulture));
        }
        return result.ToString();
    }

    private static string Unescaped(string text) => text.Contains("\\U+", StringComparison.Ordinal)
        ? System.Text.RegularExpressions.Regex.Replace(text, @"\\U\+([0-9A-Fa-f]{4})", m => ((char)Convert.ToInt32(m.Groups[1].Value, 16)).ToString())
        : text;

    // One text of extended data holds 255 bytes; a Korean letter takes two.
    private static IEnumerable<string> Pieces(string text)
    {
        var piece = new StringBuilder();
        int bytes = 0;
        foreach (char c in text)
        {
            int size = c < 128 ? 1 : 2;
            if (bytes + size > 250)
            {
                yield return piece.ToString();
                piece.Clear();
                bytes = 0;
            }
            piece.Append(c);
            bytes += size;
        }
        yield return piece.ToString();
    }

    private static void PutInfo(CadDocument document, Entity entity, List<ExtendedDataRecord> records)
    {
        var others = entity.ExtendedData.Where(x => !string.Equals(x.Key.Name, InfoAppId, StringComparison.OrdinalIgnoreCase)).ToList();
        entity.ExtendedData.Clear();
        foreach (var other in others) entity.ExtendedData.Add(other.Key, other.Value);
        if (records.Count == 0) return;
        if (!document.AppIds.Contains(InfoAppId)) document.AppIds.Add(new AppId(InfoAppId));
        entity.ExtendedData.Add(document.AppIds[InfoAppId], records);
    }

    // A copy says the same as what it was made of.
    private static void CopyInfo(CadDocument document, Entity source, Entity copy)
    {
        if (source.ExtendedData.TryGet(InfoAppId, out var info)) PutInfo(document, copy, info.Records.ToList());
    }

    // For the editor's picture: the fields as JSON in base64, which no text format changes; null when there are none.
    private static string? InfoOf(Entity entity)
    {
        if (!entity.ExtendedData.TryGet(InfoAppId, out var info)) return null;
        var fields = new List<string[]>();
        List<string>? texts = null;
        foreach (var record in info.Records.Take(5000))
            switch (record)
            {
                case ExtendedDataControlString { IsClosing: false }: texts = new(); break;
                case ExtendedDataString text: texts?.Add(text.Value ?? string.Empty); break;
                case ExtendedDataControlString:
                    if (texts is { Count: > 0 } && texts[0].Trim().Length > 0 && fields.Count < MostInfoFields) fields.Add(new[] { Unescaped(texts[0]).Trim(), Unescaped(string.Concat(texts.Skip(1))) });
                    texts = null;
                    break;
            }
        return fields.Count == 0 ? null : Convert.ToBase64String(JsonSerializer.SerializeToUtf8Bytes(fields));
    }
}
