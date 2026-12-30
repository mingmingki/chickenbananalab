using System.Diagnostics;
using System.Globalization;
using System.Reflection;
using System.Security.Cryptography;
using System.Text.Json;
using System.Text.RegularExpressions;
using ACadSharp;
using ACadSharp.Entities;
using ACadSharp.IO;
using ACadSharp.Tables;
using ACadSharp.Types.Units;
using CSMath;

namespace CblAcadSharpPoc;

internal static partial class Program
{
    private const int DefaultTimeoutSeconds = 900;

    public static int Main(string[] args)
    {
        if (args.Length >= 3 && string.Equals(args[0], "--create", StringComparison.OrdinalIgnoreCase))
            return CreateNew(args[1], args[2], args.Length >= 4 ? args[3] : null);
        if (args.Length == 2 && string.Equals(args[0], "--metadata", StringComparison.OrdinalIgnoreCase))
            return WriteMetadata(args[1]);
        // "--wires": solids and meshes as the lines of their edges, for the editor's picture.
        var wires = args.Any(x => string.Equals(x, "--wires", StringComparison.OrdinalIgnoreCase));
        if (wires) args = args.Where(x => !string.Equals(x, "--wires", StringComparison.OrdinalIgnoreCase)).ToArray();
        if ((args.Length == 3 || args.Length == 4) && string.Equals(args[0], "--dxf", StringComparison.OrdinalIgnoreCase))
            return WriteDxfFromDwg(args[1], args[2], args.Length == 4 ? args[3] : null, wires);
        if (args.Length == 3 && string.Equals(args[0], "--dwg-from-dxf", StringComparison.OrdinalIgnoreCase))
            return WriteDwgFromDxf(args[1], args[2]);
        // "--reread-metadata <path>": also write the --metadata report of the
        // reread output, so the server does not start a process to read it again.
        string? rereadMetadataPath = null;
        var metadataFlag = Array.FindIndex(args, x => string.Equals(x, "--reread-metadata", StringComparison.OrdinalIgnoreCase));
        if (metadataFlag >= 0)
        {
            if (metadataFlag + 1 >= args.Length) return Fail("--reread-metadata needs a path");
            rereadMetadataPath = Path.GetFullPath(args[metadataFlag + 1]);
            args = args.Where((_, index) => index != metadataFlag && index != metadataFlag + 1).ToArray();
        }
        // "--restore-from <path>": the drawing as the editor opened it, for
        // objects an earlier save deleted and undo brought back ("fromOpened").
        var restoreFlag = Array.FindIndex(args, x => string.Equals(x, "--restore-from", StringComparison.OrdinalIgnoreCase));
        if (restoreFlag >= 0)
        {
            if (restoreFlag + 1 >= args.Length) return Fail("--restore-from needs a path");
            RestoreSourcePath = Path.GetFullPath(args[restoreFlag + 1]);
            args = args.Where((_, index) => index != restoreFlag && index != restoreFlag + 1).ToArray();
        }
        if (args.Length < 2 || args.Length > 5)
        {
            Console.Error.WriteLine("usage: CblAcadSharpPoc <input.dwg> <output.dwg> [AC1018|AC2004]");
            return 2;
        }

        var input = Path.GetFullPath(args[0]);
        var output = Path.GetFullPath(args[1]);
        var versionName = args.Length >= 3 ? args[2] : "AC1018";
        var opsPath = args.Length >= 4 && File.Exists(args[3]) ? Path.GetFullPath(args[3]) : null;
        var edit = args.Any(x => string.Equals(x, "edit", StringComparison.OrdinalIgnoreCase));
        if (!File.Exists(input)) return Fail($"input does not exist: {input}");
        if (string.Equals(input, output, StringComparison.OrdinalIgnoreCase)) return Fail("refusing to overwrite input");
        if (!TryParseVersion(versionName, out var version)) return Fail($"unsupported target version: {versionName}");

        Directory.CreateDirectory(Path.GetDirectoryName(output)!);
        var lockPath = output + ".lock";
        var temp = output + $".tmp.{Environment.ProcessId}.{Guid.NewGuid():N}";
        var notifications = new List<object>();
        var sourceHash = Sha256(input);
        var sw = Stopwatch.StartNew();

        try
        {
            using var lockStream = AcquireLock(lockPath, TimeSpan.FromSeconds(DefaultTimeoutSeconds));
            var (before, editReport, storedAcis, sourceCodePage) = WriteEdited(input, temp, version, opsPath, edit, notifications);
            // The edited source is gone with WriteEdited; collect it before the
            // reread so the two drawings are not in memory together.
            GC.Collect();

            if (!File.Exists(temp) || new FileInfo(temp).Length < 1024) throw new InvalidDataException("writer produced an empty or implausibly small DWG");
            var rereadNotifications = new List<object>();
            var reread = Read(temp, rereadNotifications);
            var after = Snapshot(reread);
            if (after.EntityTotal == 0 && before.EntityTotal > 0) throw new InvalidDataException("writer reread has no entities");
            if (rereadMetadataPath != null)
                File.WriteAllText(rereadMetadataPath, JsonSerializer.Serialize(BuildMetadata(reread, output, rereadNotifications), new JsonSerializerOptions { WriteIndented = true }));
            File.Move(temp, output, true);
            var report = new
            {
                input,
                output,
                targetVersion = version.ToString(),
                sourceSha256 = sourceHash,
                outputSha256 = Sha256(output),
                sourceBytes = new FileInfo(input).Length,
                outputBytes = new FileInfo(output).Length,
                elapsedMs = sw.Elapsed.TotalMilliseconds,
                sourceHeaderCodePage = sourceCodePage,
                rereadHeaderCodePage = reread.Header.CodePage,
                source = before,
                reread = after,
                notifications,
                rereadNotifications,
                editReport,
                storedAcis,
                status = "written_and_reread"
            };
            Console.WriteLine(JsonSerializer.Serialize(report, new JsonSerializerOptions { WriteIndented = true }));
            return 0;
        }
        catch (Exception ex)
        {
            TryDelete(temp);
            Console.Error.WriteLine(JsonSerializer.Serialize(new { input, output, status = "failed", error = ex.ToString(), elapsedMs = sw.Elapsed.TotalMilliseconds }, new JsonSerializerOptions { WriteIndented = true }));
            return 1;
        }
        finally { TryDelete(lockPath); }
    }

    // Read, edit and write the drawing; only plain report data leaves, so the
    // document can be collected before the output is reread.
    private static (SnapshotData before, object? editReport, int storedAcis, string sourceCodePage) WriteEdited(
        string input, string temp, ACadVersion version, string? opsPath, bool edit, List<object> notifications)
    {
        var document = Read(input, notifications);
        var storedAcis = AttachStoredAcis(document);
        document.Header.Version = version;
        object? editReport = opsPath != null
            ? ApplyOperations(document, opsPath)
            : edit ? ApplyEdits(document) : null;
        var before = Snapshot(document);

        using (var writer = new DwgWriter(temp, document))
        {
            writer.Configuration.CloseStream = true;
            writer.OnNotification += (_, e) => notifications.Add(new { phase = "write", type = e.NotificationType.ToString(), e.Message, exception = e.Exception?.ToString() });
            writer.Write();
        }
        return (before, editReport, storedAcis, document.Header.CodePage);
    }

    private static int CreateNew(string outputPath, string versionName, string? opsPath)
    {
        var output = Path.GetFullPath(outputPath);
        if (!TryParseVersion(versionName, out var version)) return Fail($"unsupported target version: {versionName}");
        Directory.CreateDirectory(Path.GetDirectoryName(output)!);
        var temp = output + $".tmp.{Environment.ProcessId}.{Guid.NewGuid():N}";
        try
        {
            var document = new CadDocument(version);
            // AC1018 stores names/text in the file code page; ACadSharp defaults
            // to ANSI_1252, which turns Korean layer names and text into "??".
            // New drawings from ChickenBananaCAD use the Korean code page, as
            // Korean AutoCAD does.  ACadSharp has no "ansi_949" entry; its name
            // for KS C 5601 (DWG code page index 40) is "kcs5601".
            document.Header.CodePage = "kcs5601";
            FirstSheet(document);
            var editReport = opsPath != null && File.Exists(opsPath) ? ApplyOperations(document, opsPath) : null;
            using (var writer = new DwgWriter(temp, document))
            {
                writer.Configuration.CloseStream = true;
                writer.Write();
            }
            if (!File.Exists(temp) || new FileInfo(temp).Length < 256)
                throw new InvalidDataException("new DWG writer produced an empty file");
            var reread = Read(temp, new List<object>());
            // An empty new drawing is a valid AC1018 document.  Keep the
            // reread guard for operations that actually request entities so
            // a writer regression cannot silently discard user geometry.
            if (reread.ModelSpace.Entities.Count == 0 && HasEntityOperations(opsPath))
                throw new InvalidDataException("new DWG reread has no modelspace entities");
            File.Move(temp, output, true);
            Console.WriteLine(JsonSerializer.Serialize(new {
                output, targetVersion = version.ToString(), outputBytes = new FileInfo(output).Length,
                reread = Snapshot(reread), editReport, status = "created_and_reread"
            }));
            return 0;
        }
        catch (Exception ex)
        {
            TryDelete(temp);
            Console.Error.WriteLine(JsonSerializer.Serialize(new { output, status = "failed", error = ex.ToString() }));
            return 1;
        }
    }

    private static bool HasEntityOperations(string? path)
    {
        if (string.IsNullOrWhiteSpace(path) || !File.Exists(path)) return false;
        using var json = JsonDocument.Parse(File.ReadAllText(path));
        var root = json.RootElement;
        var operations = root.ValueKind == JsonValueKind.Array
            ? root
            : root.TryGetProperty("ops", out var ops) ? ops : default;
        if (operations.ValueKind != JsonValueKind.Array) return false;

        foreach (var operation in operations.EnumerateArray())
        {
            // What goes on a sheet leaves the model as it is.
            if (operation.TryGetProperty("space", out var space) && !string.IsNullOrEmpty(space.GetString())) continue;
            if (!operation.TryGetProperty("type", out var typeProperty)) continue;
            var type = typeProperty.GetString() ?? string.Empty;
            if (type.Equals("add_line", StringComparison.OrdinalIgnoreCase) ||
                type.Equals("add_circle", StringComparison.OrdinalIgnoreCase) ||
                type.Equals("add_arc", StringComparison.OrdinalIgnoreCase) ||
                type.Equals("add_lwpolyline", StringComparison.OrdinalIgnoreCase) ||
                type.Equals("add_text", StringComparison.OrdinalIgnoreCase) ||
                type.Equals("add_mtext", StringComparison.OrdinalIgnoreCase))
                return true;
        }
        return false;
    }

    private static int WriteDxfFromDwg(string inputPath, string outputPath, string? metadataPath = null, bool wires = false)
    {
        var input = Path.GetFullPath(inputPath);
        var output = Path.GetFullPath(outputPath);
        if (!File.Exists(input)) return Fail($"input does not exist: {input}");
        if (string.Equals(input, output, StringComparison.OrdinalIgnoreCase)) return Fail("refusing to overwrite input");
        Directory.CreateDirectory(Path.GetDirectoryName(output)!);
        var temp = output + $".tmp.{Environment.ProcessId}.{Guid.NewGuid():N}";
        var lockPath = output + ".lock";
        var notifications = new List<object>();
        var sw = Stopwatch.StartNew();
        try
        {
            using var lockStream = AcquireLock(lockPath, TimeSpan.FromSeconds(DefaultTimeoutSeconds));
            var document = Read(input, notifications);
            // The open API needs the --metadata JSON too; build it from this
            // read (before the DXF writer touches the document) instead of
            // reading the DWG a second time.
            if (metadataPath != null)
                File.WriteAllText(Path.GetFullPath(metadataPath), JsonSerializer.Serialize(BuildMetadata(document, input, notifications), new JsonSerializerOptions { WriteIndented = true }));
            var snapshot = Snapshot(document);
            if (wires) DrawWires(document, notifications);
            DxfWriter.Write(temp, document, false, notification: (_, e) => notifications.Add(new
            {
                phase = "write-dxf", type = e.NotificationType.ToString(), e.Message,
                exception = e.Exception?.ToString()
            }));
            if (!File.Exists(temp) || new FileInfo(temp).Length < 1024)
                throw new InvalidDataException("DxfWriter produced an empty or implausibly small DXF");
            File.Move(temp, output, true);
            // No DxfReader pass over the output: it only fed this report, which
            // nothing reads, and took most of the open time on large drawings.
            // The open API checks the file and the editor parses it.
            var report = new
            {
                input, output, sourceSha256 = Sha256(input), outputSha256 = Sha256(output),
                sourceBytes = new FileInfo(input).Length, outputBytes = new FileInfo(output).Length,
                elapsedMs = sw.Elapsed.TotalMilliseconds, source = snapshot,
                notifications, status = "dxf_written"
            };
            Console.WriteLine(JsonSerializer.Serialize(report, new JsonSerializerOptions { WriteIndented = true }));
            return 0;
        }
        catch (Exception ex)
        {
            TryDelete(temp);
            Console.Error.WriteLine(JsonSerializer.Serialize(new { input, output, status = "failed", error = ex.ToString(), elapsedMs = sw.Elapsed.TotalMilliseconds }, new JsonSerializerOptions { WriteIndented = true }));
            return 1;
        }
        finally { TryDelete(lockPath); }
    }

    // A DXF opened in the editor becomes an AC1018 DWG first: the editor
    // edits and saves DWGs only, and its own DXF parse keeps neither block
    // definitions nor dimensions.  The report lists, by type, objects the DXF
    // reader skipped and objects missing after the DWG write and reread.
    // A DXF header can name a layer, line type or style its tables do not have
    // (ezdxf writes $DIMSTYLE "ISO-25" without that style); the DWG writer looks
    // the names up and threw, so the whole DXF was refused.  Like AutoCAD on
    // open, those names fall back to the default entries.
    private static void FixMissingHeaderReferences(CadDocument document, List<object> notifications)
    {
        var header = document.Header;
        void Fix(string variable, string name, Func<string, bool> exists, string fallback, IEnumerable<string> names, Action<string> set)
        {
            if (name != null && exists(name)) return;
            var target = exists(fallback) ? fallback : names.FirstOrDefault();
            if (target == null) return;
            set(target);
            notifications.Add(new { phase = "read-dxf", type = "Warning", Message = $"Header {variable} names a missing entry '{name}'; using '{target}'", exception = (string?)null });
        }
        Fix("$CLAYER", header.CurrentLayerName, document.Layers.Contains, "0", document.Layers.Select(x => x.Name), v => header.CurrentLayerName = v);
        Fix("$CELTYPE", header.CurrentLineTypeName, document.LineTypes.Contains, "ByLayer", document.LineTypes.Select(x => x.Name), v => header.CurrentLineTypeName = v);
        Fix("$TEXTSTYLE", header.CurrentTextStyleName, document.TextStyles.Contains, "Standard", document.TextStyles.Select(x => x.Name), v => header.CurrentTextStyleName = v);
        Fix("$DIMSTYLE", header.CurrentDimensionStyleName, document.DimensionStyles.Contains, "Standard", document.DimensionStyles.Select(x => x.Name), v => header.CurrentDimensionStyleName = v);
        Fix("$DIMTXSTY", header.DimensionTextStyleName, document.TextStyles.Contains, "Standard", document.TextStyles.Select(x => x.Name), v => header.DimensionTextStyleName = v);
        Fix("$CMLSTYLE", header.CurrentMLineStyleName, document.MLineStyles.ContainsKey, "Standard", document.MLineStyles.Select(x => x.Name), v => header.CurrentMLineStyleName = v);
    }

    private static int WriteDwgFromDxf(string inputPath, string outputPath)
    {
        var input = Path.GetFullPath(inputPath);
        var output = Path.GetFullPath(outputPath);
        if (!File.Exists(input)) return Fail($"input does not exist: {input}");
        if (string.Equals(input, output, StringComparison.OrdinalIgnoreCase)) return Fail("refusing to overwrite input");
        Directory.CreateDirectory(Path.GetDirectoryName(output)!);
        var temp = output + $".tmp.{Environment.ProcessId}.{Guid.NewGuid():N}";
        var utf8Copy = temp + ".utf8.dxf";
        var lockPath = output + ".lock";
        var notifications = new List<object>();
        var dropped = new Dictionary<string, int>(StringComparer.Ordinal);
        void Drop(string type, int count) => dropped[type] = (dropped.TryGetValue(type, out var n) ? n : 0) + count;
        var sw = Stopwatch.StartNew();
        try
        {
            using var lockStream = AcquireLock(lockPath, TimeSpan.FromSeconds(DefaultTimeoutSeconds));
            var data = File.ReadAllBytes(input);
            var declaresCodePage = data.AsSpan().IndexOf("$DWGCODEPAGE"u8) >= 0;
            var utf8CodePage = declaresCodePage ? DeclaredCodePageOfUtf8Dxf(data) : null;
            var readPath = input;
            if (utf8CodePage != null)
            {
                readPath = utf8Copy;
                File.WriteAllBytes(readPath, WithoutDxfCodePage(data));
            }
            // CreateDefaults adds missing table entries: ChickenBananaCAD's own
            // DXF exports have only a LAYER table, and the DWG writer needs the
            // "Standard" text and dimension styles.  Entries in the file are kept.
            var document = DxfReader.Read(readPath, new DxfReaderConfiguration { CreateDefaults = true }, (_, e) =>
            {
                notifications.Add(new { phase = "read-dxf", type = e.NotificationType.ToString(), e.Message, exception = e.Exception?.ToString() });
                var message = e.Message ?? string.Empty;
                if (message.StartsWith("Entity not supported", StringComparison.Ordinal))
                {
                    var name = message[(message.LastIndexOf(':') + 1)..].Trim();
                    Drop(name.Length > 0 ? name : "ENTITY", 1);
                }
                else if (e.NotificationType == NotificationType.Error && message.StartsWith("Error while reading an entity", StringComparison.Ordinal)) Drop("ENTITY", 1);
                else if (e.NotificationType == NotificationType.Error && message.StartsWith("Error while reading a block", StringComparison.Ordinal)) Drop("BLOCK", 1);
            });
            if (utf8CodePage != null) document.Header.CodePage = utf8CodePage;
            FixMissingHeaderReferences(document, notifications);
            var sourceVersion = document.Header.Version.ToString();
            var sourceCodePage = document.Header.CodePage;
            // A DXF without $DWGCODEPAGE (ChickenBananaCAD's own exports) is read
            // as UTF-8 and keeps ACadSharp's ANSI_1252 default; it gets the
            // Korean code page, as new drawings do.
            if (!declaresCodePage || string.IsNullOrWhiteSpace(document.Header.CodePage)) document.Header.CodePage = "kcs5601";
            document.Header.Version = ACadVersion.AC1018;
            var before = Snapshot(document);
            using (var writer = new DwgWriter(temp, document))
            {
                writer.Configuration.CloseStream = true;
                writer.OnNotification += (_, e) => notifications.Add(new { phase = "write", type = e.NotificationType.ToString(), e.Message, exception = e.Exception?.ToString() });
                writer.Write();
            }
            if (!File.Exists(temp) || new FileInfo(temp).Length < 256)
                throw new InvalidDataException("writer produced an empty or implausibly small DWG");
            var rereadNotifications = new List<object>();
            var after = Snapshot(Read(temp, rereadNotifications));
            foreach (var (type, count) in before.Counts)
            {
                var written = after.Counts.TryGetValue(type, out var n) ? n : 0;
                if (written < count) Drop(type.ToUpperInvariant(), count - written);
            }
            File.Move(temp, output, true);
            Console.WriteLine(JsonSerializer.Serialize(new
            {
                input, output, sourceVersion, sourceCodePage, readAsUtf8 = utf8CodePage != null, codePage = document.Header.CodePage,
                outputBytes = new FileInfo(output).Length, elapsedMs = sw.Elapsed.TotalMilliseconds,
                source = before, reread = after, dropped, notifications, rereadNotifications, status = "dwg_written"
            }, new JsonSerializerOptions { WriteIndented = true }));
            return 0;
        }
        catch (Exception ex)
        {
            TryDelete(temp);
            Console.Error.WriteLine(JsonSerializer.Serialize(new { input, output, status = "failed", error = ex.ToString(), elapsedMs = sw.Elapsed.TotalMilliseconds }, new JsonSerializerOptions { WriteIndented = true }));
            return 1;
        }
        finally { TryDelete(lockPath); TryDelete(utf8Copy); }
    }

    // ChickenBananaCAD's DXF export wrote UTF-8 bytes under $DWGCODEPAGE
    // ANSI_949 until 2026-10-04, so its Korean read as garbage.  A text DXF
    // that declares a code page but is valid UTF-8 with non-ASCII bytes is
    // read as UTF-8 (KS C 5601 text is practically never valid UTF-8).  DXF
    // 2007 and later are UTF-8 anyway.  Returns the declared code page, or
    // null when the file is read as is.
    private static string? DeclaredCodePageOfUtf8Dxf(byte[] data)
    {
        var bytes = data.AsSpan();
        if (bytes.StartsWith("AutoCAD Binary DXF"u8)) return null;
        if (string.CompareOrdinal(DxfHeaderValue(data, "$ACADVER"u8), "AC1021") >= 0) return null;
        if (bytes.IndexOfAnyInRange((byte)0x80, (byte)0xFF) < 0 || !System.Text.Unicode.Utf8.IsValid(bytes)) return null;
        var codePage = DxfHeaderValue(data, "$DWGCODEPAGE"u8);
        return codePage.Length > 0 ? codePage : null;
    }

    // Value of a one-value HEADER variable: name, group code, value lines.
    private static string DxfHeaderValue(byte[] data, ReadOnlySpan<byte> name)
    {
        var at = data.AsSpan().IndexOf(name);
        if (at < 0) return string.Empty;
        var lines = System.Text.Encoding.ASCII.GetString(data, at, Math.Min(200, data.Length - at)).Split('\n');
        return lines.Length >= 3 ? lines[2].Trim() : string.Empty;
    }

    // The copy read hides $DWGCODEPAGE (same length, so nothing else moves),
    // which leaves the DXF reader on UTF-8.
    private static byte[] WithoutDxfCodePage(byte[] data)
    {
        var copy = (byte[])data.Clone();
        var at = copy.AsSpan().IndexOf("$DWGCODEPAGE"u8);
        "$CBLUTF8PAGE"u8.CopyTo(copy.AsSpan(at));
        return copy;
    }

    private static int WriteMetadata(string inputPath)
    {
        var input = Path.GetFullPath(inputPath);
        if (!File.Exists(input)) return Fail($"input does not exist: {input}");
        var notifications = new List<object>();
        try
        {
            var document = Read(input, notifications);
            Console.WriteLine(JsonSerializer.Serialize(BuildMetadata(document, input, notifications), new JsonSerializerOptions { WriteIndented = true }));
            return 0;
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine(JsonSerializer.Serialize(new { input, mode = "metadata", status = "failed", error = ex.ToString() }, new JsonSerializerOptions { WriteIndented = true }));
            return 1;
        }
    }

    private static object BuildMetadata(CadDocument document, string input, List<object> notifications)
    {
        var entities = new List<object>();
        AddMetadata(document.ModelSpace.Entities, "modelspace", entities);
        foreach (var block in document.BlockRecords)
        {
            if (block.Name.StartsWith("*Model", StringComparison.OrdinalIgnoreCase) ||
                block.Name.StartsWith("*Paper", StringComparison.OrdinalIgnoreCase)) continue;
            AddMetadata(block.Entities, $"block:{block.Name}", entities);
        }
        foreach (var sheet in SheetsOf(document)) AddMetadata(sheet.Entities, $"sheet:{sheet.Name}", entities);
        var layers = document.Layers
            .Select(layer => new
            {
                name = layer.Name,
                handle = Hex(layer.Handle),
                owner = layer.Owner == null ? null : Hex(layer.Owner.Handle),
                aci = layer.Color.Index,
                trueColor = RgbOf(layer.Color),
                linetype = layer.LineType == null ? null : layer.LineType.Name,
            })
            .OrderBy(layer => layer.handle, StringComparer.Ordinal)
            .ToArray();
        var semanticManifest = BuildSemanticManifest(document, entities);
        var result = new
        {
            mode = "metadata",
            input,
            codePage = document.Header.CodePage,
            layers,
            entities,
            semanticManifest,
            notifications,
            status = "read"
        };
        return result;
    }

    private static object BuildSemanticManifest(CadDocument document, List<object> metadataEntities)
    {
        static string CanonicalType(Entity entity) => entity is Insert insert && insert.IsMultiple
            ? "MINSERT"
            : entity.GetType().Name.ToUpperInvariant();

        static object TypeCounts(IEnumerable<Entity> source) => source
            .GroupBy(CanonicalType, StringComparer.Ordinal)
            .OrderBy(group => group.Key, StringComparer.Ordinal)
            .ToDictionary(group => group.Key, group => group.Count(), StringComparer.Ordinal);

        var blocks = document.BlockRecords
            .Select(block => new
            {
                name = block.Name,
                handle = Hex(block.Handle),
                anonymous = block.IsAnonymous,
                layout = block.Layout?.Name,
                childCount = block.Entities.Count,
                childTypeCounts = TypeCounts(block.Entities),
            })
            .OrderBy(item => item.name, StringComparer.OrdinalIgnoreCase)
            .ToArray();

        var inserts = metadataEntities
            .OfType<Dictionary<string, object?>>()
            .Where(item => string.Equals(item.GetValueOrDefault("type")?.ToString(), "INSERT", StringComparison.OrdinalIgnoreCase)
                        || string.Equals(item.GetValueOrDefault("type")?.ToString(), "MINSERT", StringComparison.OrdinalIgnoreCase))
            .Select(item => new
            {
                handle = item.GetValueOrDefault("handle")?.ToString(),
                space = item.GetValueOrDefault("space")?.ToString(),
                block = item.GetValueOrDefault("block") is Dictionary<string, object?> block
                    ? block.GetValueOrDefault("name")?.ToString()
                    : item.GetValueOrDefault("block")?.GetType().GetProperty("name")?.GetValue(item.GetValueOrDefault("block"))?.ToString()
                        ?? item.GetValueOrDefault("block")?.ToString(),
            })
            .OrderBy(item => item.handle, StringComparer.Ordinal)
            .ToArray();

        var layouts = (document.Layouts ?? Enumerable.Empty<ACadSharp.Objects.Layout>())
            .Select(layout => new
            {
                name = layout.Name,
                paperSpace = layout.IsPaperSpace,
                associatedBlock = layout.AssociatedBlock?.Name,
                entityCount = layout.AssociatedBlock?.Entities.Count ?? 0,
                typeCounts = layout.AssociatedBlock == null
                    ? new Dictionary<string, int>()
                    : (Dictionary<string, int>)TypeCounts(layout.AssociatedBlock.Entities),
            })
            .OrderBy(item => item.name, StringComparer.OrdinalIgnoreCase)
            .ToArray();

        var modelTypeCounts = TypeCounts(document.ModelSpace.Entities);
        var paperTypeCounts = TypeCounts(document.PaperSpace.Entities);
        var insertTargets = new HashSet<string>(
            document.BlockRecords.Select(block => block.Name),
            StringComparer.OrdinalIgnoreCase);
        var unresolvedInsertCount = inserts.Count(item => string.IsNullOrWhiteSpace(item.block) || !insertTargets.Contains(item.block));
        var styleNames = new
        {
            text = document.TextStyles.Select(style => style.Name).OrderBy(name => name, StringComparer.OrdinalIgnoreCase).ToArray(),
            linetype = document.LineTypes.Select(lineType => lineType.Name).OrderBy(name => name, StringComparer.OrdinalIgnoreCase).ToArray(),
            dimension = document.DimensionStyles.Select(style => style.Name).OrderBy(name => name, StringComparer.OrdinalIgnoreCase).ToArray(),
        };
        var unsupported = metadataEntities
            .OfType<Dictionary<string, object?>>()
            .Select(item => item.GetValueOrDefault("type")?.ToString() ?? "")
            .Where(type => type.Length > 0 && type is not ("LINE" or "ARC" or "CIRCLE" or "LWPOLYLINE" or "POLYLINE" or "TEXTENTITY" or "MTEXT" or "DIMENSIONLINEAR" or "DIMENSIONALIGNED" or "DIMENSIONANGULAR" or "DIMENSIONRADIUS" or "DIMENSIONDIAMETER" or "INSERT" or "MINSERT" or "POINT" or "HATCH" or "SOLID" or "3DSOLID" or "REGION"))
            .GroupBy(type => type, StringComparer.OrdinalIgnoreCase)
            .ToDictionary(group => group.Key.ToUpperInvariant(), group => group.Count(), StringComparer.Ordinal);

        return new
        {
            modelspace = new { entityCount = document.ModelSpace.Entities.Count, typeCounts = modelTypeCounts },
            paperspace = new { entityCount = document.PaperSpace.Entities.Count, typeCounts = paperTypeCounts },
            layouts,
            blocks,
            inserts = new { count = inserts.Length, unresolvedCount = unresolvedInsertCount, references = inserts },
            styles = styleNames,
            unsupported,
            // Extents are intentionally reported as unavailable rather than
            // guessed from renderer geometry.  Entity and structure counts
            // remain strict and this field makes that limitation explicit.
            extents = new { available = false },
        };
    }

    private static void AddMetadata(IEnumerable<Entity> source, string space, List<object> result)
    {
        foreach (var entity in source)
        {
            var type = entity is Insert insert && insert.IsMultiple ? "MINSERT" : entity.GetType().Name.ToUpperInvariant();
            var record = new Dictionary<string, object?>
            {
                ["handle"] = Hex(entity.Handle),
                ["type"] = type,
                ["owner"] = entity.Owner == null ? null : Hex(entity.Owner.Handle),
                ["space"] = space,
                ["aci"] = entity.Color.Index,
                ["trueColor"] = RgbOf(entity.Color),
                ["linetype"] = entity.LineType == null ? null : entity.LineType.Name,
                ["lineweight"] = entity.LineWeight.ToString(),
                ["layer"] = entity.Layer == null ? null : new
                {
                    handle = Hex(entity.Layer.Handle),
                    name = entity.Layer.Name,
                    owner = entity.Layer.Owner == null ? null : Hex(entity.Layer.Owner.Handle)
                }
            };
            if (entity is TextEntity text)
            {
                record["text"] = text.Value;
                record["textStyle"] = new { handle = Hex(text.Style.Handle), name = text.Style.Name };
                record["insert"] = new
                {
                    point = new[] { text.InsertPoint.X, text.InsertPoint.Y, text.InsertPoint.Z },
                    height = text.Height,
                    rotation = text.Rotation,
                    widthFactor = text.WidthFactor
                };
                record["alignment"] = new
                {
                    point = new[] { text.AlignmentPoint.X, text.AlignmentPoint.Y, text.AlignmentPoint.Z },
                    horizontal = (int)text.HorizontalAlignment,
                    vertical = (int)text.VerticalAlignment
                };
            }
            else if (entity is MText mtext)
            {
                record["text"] = mtext.Value;
                record["textStyle"] = new { handle = Hex(mtext.Style.Handle), name = mtext.Style.Name };
                record["insert"] = new
                {
                    point = new[] { mtext.InsertPoint.X, mtext.InsertPoint.Y, mtext.InsertPoint.Z },
                    height = mtext.Height,
                    rotation = mtext.Rotation
                };
            }
            if (entity is Insert blockRef)
            {
                record["block"] = blockRef.Block == null ? null : new
                {
                    handle = Hex(blockRef.Block.Handle),
                    name = blockRef.Block.Name
                };
                record["insert"] = new
                {
                    point = new[] { blockRef.InsertPoint.X, blockRef.InsertPoint.Y, blockRef.InsertPoint.Z },
                    scale = new[] { blockRef.XScale, blockRef.YScale, blockRef.ZScale },
                    rotation = blockRef.Rotation,
                    extrusion = new[] { blockRef.Normal.X, blockRef.Normal.Y, blockRef.Normal.Z },
                    rows = blockRef.RowCount,
                    columns = blockRef.ColumnCount,
                    rowSpacing = blockRef.RowSpacing,
                    columnSpacing = blockRef.ColumnSpacing,
                    wasReadAsMInsert = blockRef.WasReadAsMInsert,
                    isMultiple = blockRef.IsMultiple
                };
            }
            result.Add(record);
        }
    }

    private static string Hex(ulong handle) => handle.ToString("X", CultureInfo.InvariantCulture);

    private static object ApplyEdits(CadDocument document)
    {
        var layer = new Layer("CBL_ACADSHARP_POC_EDIT");
        document.Layers.Add(layer);
        var line = new Line(new XYZ(10, 10, 0), new XYZ(20, 10, 0)) { Layer = layer };
        var circle = new Circle(new XYZ(30, 10, 0), 5) { Layer = layer };
        var text = new MText("한글 ACadSharp POC") { InsertPoint = new XYZ(40, 10, 0), Height = 2.5, Layer = layer };
        document.ModelSpace.Entities.Add(line);
        document.ModelSpace.Entities.Add(circle);
        document.ModelSpace.Entities.Add(text);

        var movedLine = document.ModelSpace.Entities.OfType<Line>().FirstOrDefault(x => x != line);
        var changedText = document.ModelSpace.Entities.OfType<TextEntity>().FirstOrDefault();
        var movedInsert = document.ModelSpace.Entities.OfType<Insert>().FirstOrDefault();
        if (movedLine != null)
        {
            movedLine.StartPoint += new XYZ(1, 1, 0);
            movedLine.EndPoint += new XYZ(1, 1, 0);
        }
        if (changedText != null) changedText.Value += " [POC_EDIT]";
        if (movedInsert != null) movedInsert.InsertPoint += new XYZ(1, 1, 0);

        var plainBlock = document.BlockRecords.FirstOrDefault(x =>
            !x.Name.StartsWith("*", StringComparison.OrdinalIgnoreCase));
        Insert? addedPlainInsert = null;
        if (plainBlock != null)
        {
            addedPlainInsert = new Insert(plainBlock)
            {
                InsertPoint = new XYZ(60, 10, 0),
                Layer = layer
            };
            document.ModelSpace.Entities.Add(addedPlainInsert);
        }

        return new
        {
            addedLine = true,
            addedCircle = true,
            addedKoreanMText = true,
            addedLayer = layer.Name,
            addedPlainInsert = addedPlainInsert?.Handle.ToString("X"),
            addedPlainInsertIsMultiple = addedPlainInsert?.IsMultiple,
            movedLine = movedLine?.Handle.ToString("X"),
            changedText = changedText?.Handle.ToString("X"),
            movedInsert = movedInsert?.Handle.ToString("X")
        };
    }

    private static object ApplyOperations(CadDocument document, string path)
    {
        using var json = JsonDocument.Parse(File.ReadAllText(path));
        var root = json.RootElement;
        var operations = root.ValueKind == JsonValueKind.Array
            ? root
            : root.TryGetProperty("ops", out var ops) ? ops : throw new InvalidDataException("ops array is required");
        var applied = new List<object>();
        // The objects made here, by the editor's own id, for the draw order.
        var made = new Dictionary<string, Entity>(StringComparer.Ordinal);
        void Made(JsonElement op, Entity entity)
        {
            if (op.TryGetProperty("clientShapeId", out var id) && id.ValueKind == JsonValueKind.String && id.GetString() is { Length: > 0 } key) made[key] = entity;
        }

        // The ACadSharp reader can decode legacy Korean STYLE names using a
        // different code page than the browser's source DXF.  Restore the
        // canonical STYLE table metadata before writing, without counting
        // style synchronization as an entity edit operation.
        if (root.ValueKind == JsonValueKind.Object && root.TryGetProperty("textStyles", out var textStyles) && textStyles.ValueKind == JsonValueKind.Array)
        {
            foreach (var styleOp in textStyles.EnumerateArray())
                SyncTextStyle(document, styleOp);
        }

        foreach (var op in operations.EnumerateArray())
        {
            var type = RequiredString(op, "type").ToLowerInvariant();
            switch (type)
            {
                case "create_layer":
                {
                    var name = SafeName(RequiredString(op, "name"));
                    var layer = document.Layers.FirstOrDefault(x => x.Name == name);
                    if (layer == null)
                    {
                        var aci = ReadInt(op, "color", 7);
                        if (aci <= 0 || aci >= 256) aci = 7;
                        layer = new Layer(name) { Color = new Color((short)aci) };
                        document.Layers.Add(layer);
                    }
                    applied.Add(new { type, name, created = true });
                    break;
                }
                case "update_layer":
                {
                    // Layer colour, linetype, lineweight, on/off and lock edited in the layer panel.
                    var name = SafeName(RequiredString(op, "name"));
                    var layer = document.Layers.FirstOrDefault(x => string.Equals(x.Name, name, StringComparison.OrdinalIgnoreCase))
                        ?? throw new InvalidDataException($"Layer not found: {name}");
                    if (op.TryGetProperty("trueColor", out var trueColor) && trueColor.ValueKind == JsonValueKind.Number &&
                        trueColor.TryGetUInt32(out var rgb))
                    {
                        layer.Color = ColorFromRgb(rgb);
                    }
                    else if (op.TryGetProperty("aci", out var aciValue) && aciValue.ValueKind == JsonValueKind.Number)
                    {
                        var aci = aciValue.GetInt32();
                        if (aci < 1 || aci > 255) throw new InvalidDataException($"Layer colour must be ACI 1-255: {aci}");
                        layer.Color = new Color((short)aci);
                    }
                    if (op.TryGetProperty("linetype", out var lineTypeValue) && lineTypeValue.ValueKind == JsonValueKind.String)
                    {
                        layer.LineType = ResolveLineType(document, lineTypeValue.GetString());
                    }
                    if (op.TryGetProperty("lineweight", out var lineWeightValue) && lineWeightValue.ValueKind == JsonValueKind.Number)
                    {
                        var lineWeight = (LineWeightType)lineWeightValue.GetInt32();
                        if (!Enum.IsDefined(lineWeight) || lineWeight == LineWeightType.ByLayer || lineWeight == LineWeightType.ByBlock)
                            throw new InvalidDataException($"Invalid layer lineweight: {lineWeightValue.GetInt32()}");
                        layer.LineWeight = lineWeight;
                    }
                    if (op.TryGetProperty("on", out var onValue) && (onValue.ValueKind == JsonValueKind.True || onValue.ValueKind == JsonValueKind.False))
                    {
                        // Shown again: neither off nor frozen. One that is frozen is hidden already.
                        if (onValue.GetBoolean()) { layer.IsOn = true; layer.Flags &= ~LayerFlags.Frozen; }
                        else if ((layer.Flags & LayerFlags.Frozen) == 0) layer.IsOn = false;
                    }
                    if (op.TryGetProperty("locked", out var lockedValue) && (lockedValue.ValueKind == JsonValueKind.True || lockedValue.ValueKind == JsonValueKind.False))
                        layer.Flags = lockedValue.GetBoolean() ? layer.Flags | LayerFlags.Locked : layer.Flags & ~LayerFlags.Locked;
                    applied.Add(new { type, name });
                    break;
                }
                case "rename_layer":
                {
                    // The layer keeps its handle; its objects (and the current
                    // layer setting) follow because they refer to the record.
                    var name = SafeName(RequiredString(op, "name"));
                    var newName = RequiredString(op, "newName").Trim();
                    RequireTableName(newName, "layer");
                    var layer = FindLayer(document, name) ?? throw new InvalidDataException($"Layer not found: {name}");
                    if (IsProtectedLayer(layer.Name)) throw new InvalidDataException($"layer cannot be renamed: {layer.Name}");
                    if (document.Layers.Any(x => !ReferenceEquals(x, layer) && string.Equals(x.Name, newName, StringComparison.OrdinalIgnoreCase)))
                        throw new InvalidDataException($"layer already exists: {newName}");
                    var oldName = layer.Name;
                    if (!string.Equals(oldName, newName, StringComparison.Ordinal))
                    {
                        // The table's keys ignore case: a change of case goes through a free name.
                        if (string.Equals(oldName, newName, StringComparison.OrdinalIgnoreCase)) layer.Name = "CBL_RENAME_" + Guid.NewGuid().ToString("N");
                        layer.Name = newName;
                    }
                    applied.Add(new { type, name = oldName, newName });
                    break;
                }
                case "delete_layer":
                {
                    // Like PURGE: only a layer nothing refers to.
                    var name = SafeName(RequiredString(op, "name"));
                    var layer = FindLayer(document, name) ?? throw new InvalidDataException($"Layer not found: {name}");
                    if (IsProtectedLayer(layer.Name)) throw new InvalidDataException($"layer cannot be deleted: {layer.Name}");
                    var users = CountLayerUsers(document, layer);
                    if (users > 0) throw new InvalidDataException($"layer in use: {layer.Name} ({users})");
                    if (string.Equals(document.Header.CurrentLayerName, layer.Name, StringComparison.OrdinalIgnoreCase))
                        document.Header.CurrentLayerName = Layer.DefaultName;
                    if (document.Layers.Remove(layer.Name) == null) throw new InvalidDataException($"layer cannot be deleted: {layer.Name}");
                    applied.Add(new { type, name = layer.Name });
                    break;
                }
                case "create_block":
                {
                    // A block definition from the editor's BLOCK command; add_insert
                    // ops with its blockName place it.  Contents are add ops in
                    // block coordinates (the base point is the block's origin);
                    // add_copy clones an object of the file into the block.
                    var name = RequiredString(op, "name").Trim();
                    RequireTableName(name, "block");
                    if (name.StartsWith('*')) throw new InvalidDataException($"invalid block name: {name}");
                    if (document.BlockRecords.Any(x => string.Equals(x.Name, name, StringComparison.OrdinalIgnoreCase)))
                        throw new InvalidDataException($"block already exists: {name}");
                    if (!op.TryGetProperty("entities", out var parts) || parts.ValueKind != JsonValueKind.Array || parts.GetArrayLength() == 0)
                        throw new InvalidDataException("create_block requires entities");
                    var record = new BlockRecord(name);
                    if (op.TryGetProperty("basePoint", out _)) record.BlockEntity.BasePoint = ReadPoint(op, "basePoint");
                    document.BlockRecords.Add(record);
                    var sourceBlocks = parts.EnumerateArray().Select(part => AddBlockEntity(document, record, part)).ToList();
                    applied.Add(new { type, name, entities = record.Entities.Count, sourceBlocks });
                    break;
                }
                case "add_line":
                case "add_circle":
                case "add_arc":
                case "add_ellipse":
                case "add_spline":
                case "add_hatch":
                case "add_leader":
                case "add_point":
                case "add_solid":
                {
                    var entity = NewSimpleEntity(document, op, type)!;
                    SpaceOf(document, op).Entities.Add(entity);
                    Made(op, entity);
                    applied.Add(new { type, handle = entity.Handle.ToString("X"), dimensionStyle = (entity as Leader)?.Style?.Name });
                    break;
                }
                case "add_insert":
                {
                    var insert = CreateInsert(document, op);
                    insert.Layer = ResolveLayer(document, op);
                    ApplyEntityDisplayProperties(document, insert, op);
                    SpaceOf(document, op).Entities.Add(insert);
                    Made(op, insert);
                    applied.Add(new { type, handle = insert.Handle.ToString("X") });
                    break;
                }
                case "add_lwpolyline":
                {
                    var poly = (LwPolyline)NewSimpleEntity(document, op, type)!;
                    SpaceOf(document, op).Entities.Add(poly);
                    Made(op, poly);
                    applied.Add(new { type, handle = poly.Handle.ToString("X"), points = poly.Vertices.Count });
                    break;
                }
                case "add_text":
                case "add_mtext":
                {
                    var entity = NewSimpleEntity(document, op, type)!;
                    SpaceOf(document, op).Entities.Add(entity);
                    Made(op, entity);
                    applied.Add(new { type, handle = entity.Handle.ToString("X") });
                    break;
                }
                case "add_viewport":
                {
                    if (!op.TryGetProperty("space", out _)) throw new InvalidDataException("a viewport belongs to a sheet");
                    var viewport = CreateViewport(document, op);
                    var sheet = SpaceOf(document, op);
                    bool framed = EnsureSheetFrame(sheet);
                    sheet.Entities.Add(viewport);
                    Made(op, viewport);
                    applied.Add(new { type, handle = viewport.Handle.ToString("X"), sheetFrame = framed });
                    break;
                }
                case "add_dimension":
                {
                    var dimension = CreateDimension(document, op);
                    SpaceOf(document, op).Entities.Add(dimension);
                    Made(op, dimension);
                    // The visible dimension is its anonymous block.  Build it after
                    // the entity is attached to the document so the written DIMENSION
                    // has its block reference and can be rendered on reload.
                    BuildDimensionBlock(document, dimension, op);
                    applied.Add(new { type, kind = DimensionKind(dimension), handle = dimension.Handle.ToString("X"), dimensionStyle = dimension.Style.Name });
                    break;
                }
                case "transform":
                {
                    // Rotate / scale / mirror from the editor, as one plan similarity.
                    var entity = FindModelEntity(document, RequiredString(op, "handle"), op);
                    TransformEntity(entity, ReadSimilarity(op), TextLocationOf(op), TextRotationOf(op));
                    Lift(entity, op);
                    SetView(document, entity, op);
                    ApplyProperties(document, entity, op);
                    applied.Add(new { type, handle = entity.Handle.ToString("X") });
                    break;
                }
                case "set_properties":
                {
                    // Another layer, colour, linetype or lineweight; the object itself stays as it is.
                    var entity = FindModelEntity(document, RequiredString(op, "handle"), op);
                    ApplyProperties(document, entity, op);
                    applied.Add(new { type, handle = entity.Handle.ToString("X") });
                    break;
                }
                case "add_copy":
                {
                    // A copy keeps the source's kind (hatch, spline, dimension ...):
                    // the source is cloned, added and placed by the copy's transform.
                    var source = FindCopySource(document, op);
                    bool framed = source is Viewport && EnsureSheetFrame(SpaceOf(document, op));
                    var copy = CopyEntity(document, source, SpaceOf(document, op));
                    Made(op, copy);
                    TransformEntity(copy, ReadSimilarity(op), TextLocationOf(op), TextRotationOf(op));
                    Lift(copy, op);
                    SetView(document, copy, op);
                    ApplyProperties(document, copy, op);
                    applied.Add(new { type, handle = copy.Handle.ToString("X"), copyOf = source.Handle.ToString("X"), sourceBlock = (source as Dimension)?.Block?.Name, outline = (copy as Viewport)?.Boundary?.GetType().Name.ToUpperInvariant(), sheetFrame = framed });
                    break;
                }
                case "move":
                case "update":
                case "delete":
                {
                    var entity = FindModelEntity(document, RequiredString(op, "handle"), op);
                    if (type == "delete")
                    {
                        var space = SpaceOf(document, op);
                        // A viewport's outline goes with it.
                        var outline = (entity as Viewport)?.Boundary;
                        if (outline != null && ReferenceEquals(outline.Owner, space)) space.Entities.Remove(outline); else outline = null;
                        space.Entities.Remove(entity);
                        applied.Add(new { type, handle = entity.Handle.ToString("X"), outline = outline?.GetType().Name.ToUpperInvariant() });
                        break;
                    }
                    if (type == "move")
                    {
                        var delta = ReadPoint(op, "delta");
                        MoveEntity(entity, delta);
                        ApplyProperties(document, entity, op);
                    }
                    else
                    {
                        var block = (entity as Dimension)?.Block?.Name;
                        UpdateEntity(document, entity, op);
                        // Scaled in the editor, it lies as much higher as it is larger.
                        if (op.TryGetProperty("heightScale", out var higher) && higher.ValueKind == JsonValueKind.Number && higher.GetDouble() is > 0 and < 1e9) ScaleHeight(entity, higher.GetDouble());
                        if (entity is Dimension dimension)
                        {
                            BuildDimensionBlock(document, dimension, op);
                            applied.Add(new { type, handle = entity.Handle.ToString("X"), sourceBlock = block, dimensionStyle = dimension.Style.Name });
                            break;
                        }
                    }
                    applied.Add(new { type, handle = entity.Handle.ToString("X") });
                    break;
                }
                case "draw_order":
                    applied.Add(SetDrawOrder(document, op, made));
                    break;
                case "add_layout":
                    applied.Add(AddLayout(document, op));
                    break;
                case "update_layout":
                    applied.Add(UpdateLayout(document, op));
                    break;
                case "delete_layout":
                    applied.Add(DeleteLayout(document, op));
                    break;
                default:
                    throw new NotSupportedException($"Unsupported edit operation: {type}");
            }
        }

        ForgetRemovedInDrawOrder(document);
        return new { operationCount = applied.Count, applied, loadedLineTypes = LoadedLineTypes.ToArray(), scaledDimensionStyles = ScaledStyles.ToArray() };
    }

    // One object of a new block's contents; the anonymous block of a cloned dimension
    // is returned, for the save's count of objects.
    private static string? AddBlockEntity(CadDocument document, BlockRecord record, JsonElement part)
    {
        var type = RequiredString(part, "type").ToLowerInvariant();
        switch (type)
        {
            case "add_copy":
            {
                var source = FindCopySource(document, part);
                var copy = CopyEntity(document, source, record);
                TransformEntity(copy, ReadSimilarity(part), TextLocationOf(part), TextRotationOf(part));
                Lift(copy, part);
                ApplyProperties(document, copy, part);
                return (source as Dimension)?.Block?.Name;
            }
            case "add_insert":
            {
                var insert = CreateInsert(document, part);
                insert.Layer = ResolveLayer(document, part);
                ApplyEntityDisplayProperties(document, insert, part);
                record.Entities.Add(insert);
                return null;
            }
            case "add_dimension":
            {
                var dimension = CreateDimension(document, part);
                record.Entities.Add(dimension);
                BuildDimensionBlock(document, dimension, part);
                return null;
            }
            default:
                record.Entities.Add(NewSimpleEntity(document, part, type) ?? throw new NotSupportedException($"Unsupported block entity: {type}"));
                return null;
        }
    }

    // The entity of an add_line/add_circle/add_arc/add_lwpolyline/add_text/add_mtext/
    // add_ellipse/add_spline/add_hatch/add_leader/add_point/add_solid op, not yet in any block;
    // null for other ops.
    private static Entity? NewSimpleEntity(CadDocument document, JsonElement op, string type)
    {
        switch (type)
        {
            case "add_line":
            {
                var line = new Line(ReadPoint(op, "start"), ReadPoint(op, "end")) { Layer = ResolveLayer(document, op) };
                ApplyEntityDisplayProperties(document, line, op);
                return line;
            }
            case "add_circle":
            {
                var circle = new Circle(ReadPoint(op, "center"), ReadDouble(op, "radius", 1)) { Layer = ResolveLayer(document, op) };
                ApplyEntityDisplayProperties(document, circle, op);
                return circle;
            }
            case "add_arc":
            {
                // Angles are radians, counter-clockwise from start to end (DXF convention).
                var arc = new Arc(ReadPoint(op, "center"), ReadDouble(op, "radius", 1),
                    ReadDouble(op, "startAngle", 0), ReadDouble(op, "endAngle", Math.PI)) { Layer = ResolveLayer(document, op) };
                ApplyEntityDisplayProperties(document, arc, op);
                return arc;
            }
            case "add_lwpolyline":
            {
                var points = op.GetProperty("points").EnumerateArray()
                    .Select(x => new LwPolyline.Vertex(ReadDouble(x, 0), ReadDouble(x, 1))).ToArray();
                if (points.Length < 2) throw new InvalidDataException("add_lwpolyline requires two points");
                ApplyBulges(points, op, null);
                var poly = new LwPolyline(points) { IsClosed = ReadBool(op, "closed") };
                var width = ReadDouble(op, "width", 0);
                if (width > 0) poly.ConstantWidth = width;
                else if (op.TryGetProperty("widths", out var widths) && widths.ValueKind == JsonValueKind.Array)
                    // [start, end] of each vertex: an arrow head, a tapered line.
                    for (var i = 0; i < points.Length && i < widths.GetArrayLength(); i++)
                        (points[i].StartWidth, points[i].EndWidth) = (FiniteAt(widths[i], 0), FiniteAt(widths[i], 1));
                poly.Layer = ResolveLayer(document, op);
                ApplyEntityDisplayProperties(document, poly, op);
                return poly;
            }
            case "add_ellipse":
            {
                // The major axis is a vector from the centre; parameters are radians.
                var axis = ReadPoint(op, "majorAxis");
                var ratio = ReadDouble(op, "ratio", 1);
                if (Math.Sqrt(axis.X * axis.X + axis.Y * axis.Y) < 1e-12 || !(ratio > 1e-9 && ratio <= 1 + 1e-9))
                    throw new InvalidDataException("invalid ellipse axes");
                var ellipse = new Ellipse
                {
                    Center = ReadPoint(op, "center"), MajorAxisEndPoint = axis, RadiusRatio = Math.Min(1, ratio),
                    StartParameter = ReadDouble(op, "startParameter", 0), EndParameter = ReadDouble(op, "endParameter", 2 * Math.PI),
                    Layer = ResolveLayer(document, op),
                };
                ApplyEntityDisplayProperties(document, ellipse, op);
                return ellipse;
            }
            case "add_spline":
            {
                // A clamped, non-rational B-spline by its control points and knots.
                var spline = new Spline { Degree = ReadInt(op, "degree", 3) };
                foreach (var x in op.GetProperty("controlPoints").EnumerateArray()) spline.ControlPoints.Add(new XYZ(FiniteAt(x, 0), FiniteAt(x, 1), 0));
                foreach (var x in op.GetProperty("knots").EnumerateArray()) spline.Knots.Add(x.GetDouble());
                if (spline.Degree is < 1 or > 5 || spline.ControlPoints.Count <= spline.Degree ||
                    spline.Knots.Count != spline.ControlPoints.Count + spline.Degree + 1 ||
                    spline.Knots.Where((k, i) => !double.IsFinite(k) || i > 0 && k < spline.Knots[i - 1]).Any())
                    throw new InvalidDataException("invalid spline control points or knots");
                spline.Layer = ResolveLayer(document, op);
                ApplyEntityDisplayProperties(document, spline, op);
                return spline;
            }
            case "add_hatch":
                return NewHatch(document, op);
            case "add_leader":
            {
                var leader = new Leader { ArrowHeadEnabled = !op.TryGetProperty("arrow", out _) || ReadBool(op, "arrow"), PathType = LeaderPathType.StraightLineSegments };
                foreach (var x in op.GetProperty("points").EnumerateArray()) leader.Vertices.Add(new XYZ(FiniteAt(x, 0), FiniteAt(x, 1), 0));
                if (leader.Vertices.Count < 2) throw new InvalidDataException("add_leader requires two points");
                leader.Style = ResolveDimensionStyle(document, op);
                leader.TextHeight = leader.Style.TextHeight;
                leader.Layer = ResolveLayer(document, op);
                ApplyEntityDisplayProperties(document, leader, op);
                return leader;
            }
            case "add_point":
            {
                var point = new Point(ReadPoint(op, "point")) { Layer = ResolveLayer(document, op) };
                ApplyEntityDisplayProperties(document, point, op);
                return point;
            }
            case "add_solid":
            {
                // A solid made in the editor: ACIS text, read here before it goes into the drawing.
                var data = System.Text.Encoding.ASCII.GetBytes(RequiredString(op, "sat"));
                if (data.Length > 8_000_000) throw new InvalidDataException("solid too large");
                if (new AcisBody(data).Brep(out var why) == null) throw new InvalidDataException($"invalid solid: {why}");
                var solid = new Solid3D { Layer = ResolveLayer(document, op), ModelerFormatVersion = 1, AcisData = data };
                ApplyEntityDisplayProperties(document, solid, op);
                return solid;
            }
            case "add_text":
            case "add_mtext":
            {
                var layer = ResolveLayer(document, op);
                var value = op.TryGetProperty("text", out var text) ? text.GetString() : op.GetProperty("value").GetString();
                if (type == "add_mtext")
                {
                    var mtext = new MText(value ?? string.Empty) { InsertPoint = ReadPoint(op, "insert"), Layer = layer };
                    mtext.Height = ReadDouble(op, "height", 250);
                    var turn = ReadDouble(op, "rotation", 0);
                    // Held by its top left corner, or the middle or right end of its top (2, 3).
                    mtext.AttachmentPoint = ReadInt(op, "attachment", 1) switch { 2 => AttachmentPointType.TopCenter, 3 => AttachmentPointType.TopRight, _ => AttachmentPointType.TopLeft };
                    var wrap = ReadDouble(op, "width", 0);
                    if (double.IsFinite(wrap) && wrap > 0) mtext.RectangleWidth = wrap;
                    var spacing = ReadDouble(op, "lineSpacing", 1);
                    if (double.IsFinite(spacing) && spacing > 0) mtext.LineSpacing = Math.Clamp(spacing, 0.25, 4);
                    if (Math.Abs(turn) > 1e-12) mtext.AlignmentPoint = new XYZ(Math.Cos(turn), Math.Sin(turn), 0);
                    ApplyEntityDisplayProperties(document, mtext, op);
                    ApplyTextStyle(document, mtext, op);
                    return mtext;
                }
                var entity = new TextEntity { Value = value ?? string.Empty, InsertPoint = ReadPoint(op, "insert"), Layer = layer };
                entity.Height = ReadDouble(op, "height", 250);
                entity.Rotation = ReadDouble(op, "rotation", 0);
                ApplyEntityDisplayProperties(document, entity, op);
                ApplyTextStyle(document, entity, op);
                return entity;
            }
            default:
                return null;
        }
    }

    private static double FiniteAt(JsonElement array, int index)
    {
        var value = ReadDouble(array, index);
        return double.IsFinite(value) ? value : throw new InvalidDataException("invalid coordinate");
    }

    // A HATCH drawn in the editor: closed polyline loops (the first one outside,
    // islands after it) filled solid or by pattern line families.  The families
    // come as the file stores them: already turned and scaled, dash lengths with
    // gaps negative.
    private static Hatch NewHatch(CadDocument document, JsonElement op)
    {
        var solid = ReadBool(op, "solid");
        var name = op.TryGetProperty("pattern", out var patternName) ? patternName.GetString() ?? "SOLID" : "SOLID";
        if (solid) name = "SOLID";
        RequireTableName(name, "hatch pattern");
        var hatch = new Hatch { IsSolid = solid, Pattern = new HatchPattern(name), PatternType = (HatchPatternType)1 /* predefined (DXF 76) */, Style = HatchStyleType.Normal, Layer = ResolveLayer(document, op) };
        var vertexCount = 0;
        foreach (var path in op.GetProperty("paths").EnumerateArray())
        {
            var points = path.GetProperty("points");
            var bulges = path.TryGetProperty("bulges", out var b) && b.ValueKind == JsonValueKind.Array ? b : (JsonElement?)null;
            var count = points.GetArrayLength();
            if (count < 2 || count < 3 && bulges == null) throw new InvalidDataException("a hatch boundary needs three points");
            if (bulges is JsonElement given && given.GetArrayLength() != count) throw new InvalidDataException("hatch bulges must match the point count");
            if ((vertexCount += count) > 200000) throw new InvalidDataException("the hatch boundary has too many points");
            var vertices = new List<XYZ>(count);
            for (var i = 0; i < count; i++) vertices.Add(new XYZ(FiniteAt(points[i], 0), FiniteAt(points[i], 1), bulges is JsonElement z ? FiniteAt(z, i) : 0));
            var boundary = new Hatch.BoundaryPath { Flags = hatch.Paths.Count == 0 ? BoundaryPathFlags.External : BoundaryPathFlags.Default };
            boundary.Edges.Add(new Hatch.BoundaryPath.Polyline(vertices));
            hatch.Paths.Add(boundary);
        }
        if (hatch.Paths.Count == 0) throw new InvalidDataException("a hatch needs a boundary");
        if (!solid)
        {
            foreach (var family in op.GetProperty("lines").EnumerateArray())
            {
                var origin = family.GetProperty("base");
                var offset = family.GetProperty("offset");
                var line = new HatchPattern.Line { Angle = ReadDouble(family, "angle", 0), BasePoint = new XY(FiniteAt(origin, 0), FiniteAt(origin, 1)), Offset = new XY(FiniteAt(offset, 0), FiniteAt(offset, 1)) };
                if (family.TryGetProperty("dashes", out var dashes) && dashes.ValueKind == JsonValueKind.Array)
                    for (var i = 0; i < dashes.GetArrayLength(); i++) line.DashLengths.Add(FiniteAt(dashes, i));
                if (Math.Abs(line.LineOffset) < 1e-12 || line.DashLengths.Count > 12) throw new InvalidDataException("invalid hatch pattern line");
                hatch.Pattern.Lines.Add(line);
            }
            if (hatch.Pattern.Lines.Count is 0 or > 100) throw new InvalidDataException("invalid hatch pattern");
            // The setters would turn and scale the lines again; set the values only.
            SetField(hatch, "_patternAngle", NormalizeAngle(ReadDouble(op, "angle", 0)));
            SetField(hatch, "_patternScale", Math.Max(1e-9, ReadDouble(op, "scale", 1)));
        }
        if (op.TryGetProperty("seed", out _))
        {
            var seed = ReadPoint(op, "seed");
            hatch.SeedPoints.Add(new XY(seed.X, seed.Y));
        }
        ApplyEntityDisplayProperties(document, hatch, op);
        return hatch;
    }

    private static Layer? FindLayer(CadDocument document, string name) =>
        document.Layers.FirstOrDefault(x => string.Equals(x.Name, name, StringComparison.OrdinalIgnoreCase));

    private static bool IsProtectedLayer(string name) =>
        string.Equals(name, Layer.DefaultName, StringComparison.OrdinalIgnoreCase) || string.Equals(name, "Defpoints", StringComparison.OrdinalIgnoreCase);

    // AutoCAD's rule for layer and block names.
    private static void RequireTableName(string name, string kind)
    {
        if (string.IsNullOrWhiteSpace(name) || name.Length > 255 || name.IndexOfAny("<>/\\\":;?*|,=`".ToCharArray()) >= 0)
            throw new InvalidDataException($"invalid {kind} name: {name}");
    }

    // Objects anywhere in the drawing that are on the layer: entities of every
    // block (model and paper space included), block attributes, polyline
    // vertices, the block's own BLOCK/ENDBLK and viewports that freeze it.
    private static int CountLayerUsers(CadDocument document, Layer layer)
    {
        bool On(Entity? entity) => entity != null && string.Equals(entity.Layer?.Name, layer.Name, StringComparison.OrdinalIgnoreCase);
        var count = 0;
        foreach (var block in document.BlockRecords)
        {
            if (On(block.BlockEntity)) count++;
            if (On(block.BlockEnd)) count++;
            foreach (var entity in block.Entities)
            {
                if (On(entity)) count++;
                if (entity is Insert insert) count += insert.Attributes.Count(On);
                if (entity is Viewport viewport) count += viewport.FrozenLayers.Count(x => string.Equals(x.Name, layer.Name, StringComparison.OrdinalIgnoreCase));
                if (entity is IPolyline && entity.GetType().GetProperty("Vertices")?.GetValue(entity) is System.Collections.IEnumerable vertices)
                    count += vertices.OfType<Entity>().Count(On);
            }
        }
        return count;
    }

    // Linetypes of acadiso.lin (millimetres; acad.lin's inch patterns for an
    // imperial drawing), loaded when an edit uses one the drawing does not have.
    private static readonly Dictionary<string, (string Description, double[] Pattern)> StandardLineTypes = BuildStandardLineTypes();
    private static readonly List<string> LoadedLineTypes = new();
    // Styles made because a leader was scaled; the save's check of the styles knows them by this.
    private static readonly List<string> ScaledStyles = new();

    private static Dictionary<string, (string, double[])> BuildStandardLineTypes()
    {
        var bases = new (string Name, string Description, double[] Pattern)[]
        {
            ("BORDER", "Border __ __ . __ __ . __ __ . __ __ . __ __ .", new[] { 12.7, -6.35, 12.7, -6.35, 0, -6.35 }),
            ("CENTER", "Center ____ _ ____ _ ____ _ ____ _ ____ _ ____", new[] { 31.75, -6.35, 6.35, -6.35 }),
            ("DASHDOT", "Dash dot __ . __ . __ . __ . __ . __ . __ . __", new[] { 12.7, -6.35, 0, -6.35 }),
            ("DASHED", "Dashed __ __ __ __ __ __ __ __ __ __ __ __ __ _", new[] { 12.7, -6.35 }),
            ("DIVIDE", "Divide ____ . . ____ . . ____ . . ____ . . ____", new[] { 12.7, -6.35, 0, -6.35, 0, -6.35 }),
            ("DOT", "Dot . . . . . . . . . . . . . . . . . . . . . . . .", new[] { 0, -6.35 }),
            ("HIDDEN", "Hidden __ __ __ __ __ __ __ __ __ __ __ __ __ __", new[] { 6.35, -3.175 }),
            ("PHANTOM", "Phantom ______  __  __  ______  __  __  ______", new[] { 31.75, -6.35, 6.35, -6.35, 6.35, -6.35 }),
        };
        var result = new Dictionary<string, (string, double[])>(StringComparer.OrdinalIgnoreCase);
        foreach (var (name, description, pattern) in bases)
        {
            result[name] = (description, pattern);
            result[name + "2"] = (description + " (.5x)", pattern.Select(x => x * 0.5).ToArray());
            result[name + "X2"] = (description + " (2x)", pattern.Select(x => x * 2).ToArray());
        }
        return result;
    }

    // Editor names for linetypes whose AutoCAD name differs.
    private static string StandardLineTypeKey(string name)
    {
        var key = new string(name.ToUpperInvariant().Where(char.IsLetterOrDigit).ToArray());
        if (key.StartsWith("DOTTED", StringComparison.Ordinal)) return "DOT" + key["DOTTED".Length..];
        if (key.StartsWith("DASHDOTDOT", StringComparison.Ordinal)) return "DIVIDE" + key["DASHDOTDOT".Length..];
        return key;
    }

    // The drawing's linetype of that name; else the standard one under its
    // AutoCAD name, from the drawing or loaded into it.
    private static LineType ResolveLineType(CadDocument document, string? raw)
    {
        var name = CanonicalLineTypeName(raw);
        var found = document.LineTypes.FirstOrDefault(x => string.Equals(x.Name, name, StringComparison.OrdinalIgnoreCase));
        if (found != null) return found;
        var key = StandardLineTypeKey(name);
        if (!StandardLineTypes.TryGetValue(key, out var standard)) throw new InvalidDataException($"Linetype not found: {name}");
        found = document.LineTypes.FirstOrDefault(x => string.Equals(x.Name, key, StringComparison.OrdinalIgnoreCase));
        if (found != null) return found;
        var unit = document.Header.MeasurementUnits == ACadSharp.Header.MeasurementUnits.English ? 1 / 25.4 : 1.0;
        var lineType = new LineType(key) { Description = standard.Description };
        foreach (var length in standard.Pattern) lineType.AddSegment(new LineType.Segment { Length = length * unit });
        document.LineTypes.Add(lineType);
        LoadedLineTypes.Add(lineType.Name);
        return lineType;
    }

    private static Entity FindModelEntity(CadDocument document, string rawHandle, JsonElement? operation = null)
    {
        var canonical = NormalizeHandle(rawHandle);
        if (string.IsNullOrEmpty(canonical) || !ulong.TryParse(canonical, NumberStyles.HexNumber, CultureInfo.InvariantCulture, out var handle))
            throw new InvalidDataException($"Invalid entity handle: {rawHandle}");
        var space = operation is { } where ? SpaceOf(document, where) : document.ModelSpace;
        var entity = space.Entities.FirstOrDefault(x => x.Handle == handle);
        // ACadSharp and LibreDWG can assign different handles while reading
        // the same source INSERT.  The browser operation carries the stable
        // INSERT identity; resolve only an unambiguous block/name+point match.
        if (entity == null && operation is { } op &&
            op.TryGetProperty("entity", out var entityType))
        {
            if (string.Equals(entityType.GetString(), "INSERT", StringComparison.OrdinalIgnoreCase) &&
                op.TryGetProperty("blockName", out var blockName) && op.TryGetProperty("insert", out _))
            {
                var wantedName = blockName.GetString() ?? string.Empty;
                var wantedPoint = ReadPoint(op, "insert");
                var matches = space.Entities.OfType<Insert>()
                    .Where(x => x.Block != null && string.Equals(x.Block.Name, wantedName, StringComparison.OrdinalIgnoreCase))
                    .Where(x => Math.Abs(x.InsertPoint.X - wantedPoint.X) <= 1e-5 && Math.Abs(x.InsertPoint.Y - wantedPoint.Y) <= 1e-5)
                    .ToList();
                if (matches.Count == 1) entity = matches[0];
            }
            else if (string.Equals(entityType.GetString(), "LINE", StringComparison.OrdinalIgnoreCase) &&
                     op.TryGetProperty("start", out _) && op.TryGetProperty("end", out _))
            {
                var wantedStart = ReadPoint(op, "start");
                var wantedEnd = ReadPoint(op, "end");
                var matches = space.Entities.OfType<Line>().Where(x =>
                    (Math.Abs(x.StartPoint.X - wantedStart.X) <= 1e-5 && Math.Abs(x.StartPoint.Y - wantedStart.Y) <= 1e-5 &&
                     Math.Abs(x.EndPoint.X - wantedEnd.X) <= 1e-5 && Math.Abs(x.EndPoint.Y - wantedEnd.Y) <= 1e-5) ||
                    (Math.Abs(x.StartPoint.X - wantedEnd.X) <= 1e-5 && Math.Abs(x.StartPoint.Y - wantedEnd.Y) <= 1e-5 &&
                     Math.Abs(x.EndPoint.X - wantedStart.X) <= 1e-5 && Math.Abs(x.EndPoint.Y - wantedStart.Y) <= 1e-5))
                    .ToList();
                if (matches.Count == 1) entity = matches[0];
            }
        }
        if (entity == null) throw new InvalidDataException($"entity not found: {rawHandle}");
        // The first viewport of a sheet is the sheet itself, not a window on it.
        if (entity is Viewport { RepresentsPaper: true }) throw new NotSupportedException("Edit is not supported for Viewport (the sheet itself)");
        return entity;
    }

    private static string NormalizeHandle(string? value)
    {
        if (string.IsNullOrWhiteSpace(value)) return string.Empty;
        var text = value.Trim();
        if (text.StartsWith("0x", StringComparison.OrdinalIgnoreCase)) text = text[2..];
        text = text.ToUpperInvariant();
        if (text.Length == 0 || text.Any(c => !Uri.IsHexDigit(c))) return string.Empty;
        text = text.TrimStart('0');
        return text.Length == 0 ? "0" : text;
    }

    private static void MoveEntity(Entity entity, XYZ delta)
    {
        switch (entity)
        {
            case Line line: line.StartPoint += delta; line.EndPoint += delta; break;
            // The points of an arc, circle, polyline, text, block reference, solid
            // and hatch are in the entity's own coordinates (OCS): the world move
            // is turned into them.
            case Circle circle: circle.Center += ToOcs(delta, circle.Normal); break;
            case LwPolyline poly:
            {
                var d = ToOcs(delta, poly.Normal);
                foreach (var vertex in poly.Vertices) vertex.Location += new XY(d.X, d.Y);
                poly.Elevation += d.Z;
                break;
            }
            // The old kind of polyline (POLYLINE with VERTEX objects): a 2D one is
            // in its own coordinates like an LWPOLYLINE, a 3D one in the world's.
            case Polyline2D heavy:
            {
                var d = ToOcs(delta, heavy.Normal);
                foreach (var vertex in heavy.Vertices) vertex.Location += new XYZ(d.X, d.Y, 0);
                heavy.Elevation += d.Z;
                break;
            }
            case Polyline3D heavy:
                foreach (var vertex in heavy.Vertices) vertex.Location += delta;
                break;
            case TextEntity text: text.InsertPoint += ToOcs(delta, text.Normal); break;
            case MText mtext: mtext.InsertPoint += delta; break;
            case Insert insert:
                insert.InsertPoint += ToOcs(delta, insert.Normal);
                MoveAttributes(insert, delta);
                break;
            // The kinds below are drawn by the editor but not rebuilt by it, so a
            // move is all it can ask for.  Only points move; ACadSharp's
            // ApplyTransform is not used because it also translates direction
            // vectors (spline tangents, the ellipse minor axis, the hatch
            // pattern axis) and does nothing for a MULTILEADER.
            case Spline spline:
                for (int i = 0; i < spline.ControlPoints.Count; i++) spline.ControlPoints[i] += delta;
                for (int i = 0; i < spline.FitPoints.Count; i++) spline.FitPoints[i] += delta;
                break;
            case Ellipse ellipse: ellipse.Center += delta; break;
            case Solid solid:
            {
                var d = ToOcs(delta, solid.Normal);
                solid.FirstCorner += d; solid.SecondCorner += d; solid.ThirdCorner += d; solid.FourthCorner += d;
                break;
            }
            case Face3D face:
                face.FirstCorner += delta; face.SecondCorner += delta; face.ThirdCorner += delta; face.FourthCorner += delta;
                break;
            case Point point: point.Location += delta; break;
            case Leader leader:
                for (int i = 0; i < leader.Vertices.Count; i++) leader.Vertices[i] += delta;
                break;
            case Hatch hatch: MoveHatch(hatch, delta); break;
            case Dimension dimension: MoveDimension(dimension, delta); break;
            case MultiLeader multiLeader: MoveMultiLeader(multiLeader, delta); break;
            case ModelerGeometry solid: PlaceSolid(solid, new Similarity(1, 0, 0, 1, delta.X, delta.Y), delta.Z); break;
            case Mesh mesh:
                for (int i = 0; i < mesh.Vertices.Count; i++) mesh.Vertices[i] += delta;
                break;
            case PolyfaceMesh mesh:
                foreach (var vertex in mesh.Vertices) vertex.Location += delta;
                break;
            case PolygonMesh mesh:
                foreach (var vertex in mesh.Vertices) vertex.Location += delta;
                break;
            // Its corners are world points; the way on and across at each stay.
            case MLine lines:
                lines.StartPoint += delta;
                foreach (var vertex in lines.Vertices) vertex.Position += delta;
                break;
            case Viewport viewport: viewport.Center += delta; if (viewport.Boundary != null) MoveEntity(viewport.Boundary, delta); break;
            default: throw new NotSupportedException($"Move is not supported for {entity.GetType().Name}");
        }
    }

    // A plan similarity x' = a·x + c·y + e, y' = b·x + d·y + f: the editor's
    // rotate, uniform scale and mirror (with any move), never a shear.
    private readonly struct Similarity
    {
        public readonly double A, B, C, D, E, F;
        // How far the object's plane goes up: only a tilted one, whose plane does not stay where it is.
        public readonly double Up;
        public Similarity(double a, double b, double c, double d, double e, double f, double up = 0) { A = a; B = b; C = c; D = d; E = e; F = f; Up = up; }
        public double Determinant => A * D - B * C;
        public double Scale => Math.Sqrt(Math.Abs(Determinant));
        public bool Mirror => Determinant < 0;
        public double Rotation => Math.Atan2(B, A);
        public bool Linear => Math.Abs(A - 1) < 1e-12 && Math.Abs(B) < 1e-12 && Math.Abs(C) < 1e-12 && Math.Abs(D - 1) < 1e-12;
        // A height over the plan grows with the object.
        public double Height(double z) => Math.Abs(Scale - 1) < 1e-12 ? z + Up : z * Scale + Up;
        public XYZ Point(XYZ p) => new XYZ(A * p.X + C * p.Y + E, B * p.X + D * p.Y + F, Height(p.Z));
        public XY Point(XY p) => new XY(A * p.X + C * p.Y + E, B * p.X + D * p.Y + F);
        public XYZ Vector(XYZ v) => new XYZ(A * v.X + C * v.Y, B * v.X + D * v.Y, Height(v.Z) - Up);
        public XY Vector(XY v) => new XY(A * v.X + C * v.Y, B * v.X + D * v.Y);
        // The image of an angle measured from the X axis (radians).
        public double Angle(double angle) => Rotation + (Mirror ? -angle : angle);
        // The same transform for coordinates whose x runs the other way (the
        // OCS of an object with the normal (0, 0, -1)): flip, transform, flip.
        public Similarity Flipped => new Similarity(A, -B, -C, D, -E, F);
    }

    private static Similarity ReadSimilarity(JsonElement op)
    {
        var m = op.GetProperty("matrix");
        if (m.GetArrayLength() != 6) throw new InvalidDataException("matrix needs [a, b, c, d, e, f]");
        var t = new Similarity(ReadDouble(m, 0), ReadDouble(m, 1), ReadDouble(m, 2), ReadDouble(m, 3), ReadDouble(m, 4), ReadDouble(m, 5));
        double u = t.A * t.A + t.B * t.B, v = t.C * t.C + t.D * t.D;
        if (u < 1e-24 || Math.Abs(u - v) > 1e-9 * Math.Max(u, v) || Math.Abs(t.A * t.C + t.B * t.D) > 1e-9 * Math.Max(u, v))
            throw new NotSupportedException("Transform is not supported for a non-uniform scale or shear");
        return t;
    }

    // Where the editor shows a mirrored multileader's text ("textLocation").
    private static XYZ? TextLocationOf(JsonElement op) => op.TryGetProperty("textLocation", out var value) && value.ValueKind == JsonValueKind.Array ? ReadPoint(op, "textLocation") : null;
    private static double? TextRotationOf(JsonElement op) => op.TryGetProperty("textRotation", out var value) && value.TryGetDouble(out var r) && double.IsFinite(r) ? r : null;

    private static void TransformEntity(Entity entity, Similarity m, XYZ? textLocation = null, double? textRotation = null)
    {
        if (m.Linear)
        {
            if (Math.Abs(m.E) > 0 || Math.Abs(m.F) > 0) MoveEntity(entity, new XYZ(m.E, m.F, 0));
            return;
        }
        // An object kept in its own coordinates turns there.  Flipped (normal
        // straight down), x runs the other way, so the transform is flipped too;
        // a tilted one turns with its plane.
        if (OcsNormalOf(entity) is XYZ normal && !IsPlanNormal(normal))
        {
            if (IsFlippedNormal(normal)) m = m.Flipped;
            else
            {
                (m, var turned) = InPlane(m, normal);
                SetOcsNormal(entity, turned);
            }
        }
        double s = m.Scale;
        if (Math.Abs(s - 1) > 1e-12) ScaleThickness(entity, s);
        switch (entity)
        {
            case Line line: line.StartPoint = m.Point(line.StartPoint); line.EndPoint = m.Point(line.EndPoint); break;
            case Arc arc:
            {
                double start = arc.StartAngle, end = arc.EndAngle;
                arc.Center = m.Point(arc.Center);
                arc.Radius *= s;
                // A mirrored counter-clockwise arc runs the other way: swap its ends.
                arc.StartAngle = m.Mirror ? m.Angle(end) : m.Angle(start);
                arc.EndAngle = m.Mirror ? m.Angle(start) : m.Angle(end);
                break;
            }
            case Circle circle: circle.Center = m.Point(circle.Center); circle.Radius *= s; break;
            case LwPolyline poly:
                poly.Elevation = m.Height(poly.Elevation);
                foreach (var vertex in poly.Vertices)
                {
                    vertex.Location = m.Point(vertex.Location);
                    if (m.Mirror) vertex.Bulge = -vertex.Bulge;
                    vertex.StartWidth *= s; vertex.EndWidth *= s;
                }
                poly.ConstantWidth *= s;
                break;
            case Polyline2D heavy:
                heavy.Elevation = m.Height(heavy.Elevation);
                foreach (var vertex in heavy.Vertices)
                {
                    var at = m.Point(new XY(vertex.Location.X, vertex.Location.Y));
                    vertex.Location = new XYZ(at.X, at.Y, m.Height(vertex.Location.Z) - m.Up);
                    if (m.Mirror) vertex.Bulge = -vertex.Bulge;
                    // The tangent a curve fit uses at the vertex.
                    if (vertex.Flags.HasFlag(VertexFlags.CurveFitTangent)) vertex.CurveTangent = NormalizeAngle(m.Angle(vertex.CurveTangent));
                    vertex.StartWidth *= s; vertex.EndWidth *= s;
                }
                heavy.StartWidth *= s; heavy.EndWidth *= s;
                break;
            case Polyline3D heavy:
                foreach (var vertex in heavy.Vertices) vertex.Location = m.Point(vertex.Location);
                break;
            case Spline spline:
                for (int i = 0; i < spline.ControlPoints.Count; i++) spline.ControlPoints[i] = m.Point(spline.ControlPoints[i]);
                for (int i = 0; i < spline.FitPoints.Count; i++) spline.FitPoints[i] = m.Point(spline.FitPoints[i]);
                spline.StartTangent = m.Vector(spline.StartTangent);
                spline.EndTangent = m.Vector(spline.EndTangent);
                break;
            case Ellipse ellipse:
            {
                // Centre and axis are world points; facing down only runs the
                // parameter the other way round, which a plan transform keeps.
                if (!IsPlanNormal(ellipse.Normal) && !IsFlippedNormal(ellipse.Normal)) ellipse.Normal = m.Vector(ellipse.Normal).Normalize();
                double start = ellipse.StartParameter, end = ellipse.EndParameter;
                ellipse.Center = m.Point(ellipse.Center);
                ellipse.MajorAxisEndPoint = m.Vector(ellipse.MajorAxisEndPoint);
                // Mirrored, the point at parameter t is at -t of the new axes.
                if (m.Mirror)
                {
                    // Keep the span: a full ellipse stays 0..2π.
                    ellipse.StartParameter = NormalizeAngle(-end);
                    ellipse.EndParameter = ellipse.StartParameter + (end - start);
                }
                break;
            }
            case Solid solid:
                solid.FirstCorner = m.Point(solid.FirstCorner); solid.SecondCorner = m.Point(solid.SecondCorner);
                solid.ThirdCorner = m.Point(solid.ThirdCorner); solid.FourthCorner = m.Point(solid.FourthCorner);
                break;
            case Face3D face:
                face.FirstCorner = m.Point(face.FirstCorner); face.SecondCorner = m.Point(face.SecondCorner);
                face.ThirdCorner = m.Point(face.ThirdCorner); face.FourthCorner = m.Point(face.FourthCorner);
                break;
            case Point point: point.Location = m.Point(point.Location); break;
            case Leader leader:
                for (int i = 0; i < leader.Vertices.Count; i++) leader.Vertices[i] = m.Point(leader.Vertices[i]);
                leader.HorizontalDirection = m.Vector(leader.HorizontalDirection).Normalize();
                if (Math.Abs(s - 1) > 1e-9)
                {
                    // Its arrow has the size of its style.
                    leader.TextHeight *= s;
                    if (leader.Document != null && leader.Style != null) leader.Style = ScaledDimensionStyle(leader.Document, leader.Style, s);
                }
                break;
            // Mirrored (a dimension's text), a text stays readable (AutoCAD's
            // MIRRTEXT 0): its points are mirrored and it runs along the mirrored
            // direction, turned the readable way round -- the editor's mirror
            // command does the same.
            case TextEntity text:
                text.InsertPoint = m.Point(text.InsertPoint);
                text.AlignmentPoint = m.Point(text.AlignmentPoint);
                text.Rotation = m.Mirror ? ReadableAngle(m.Angle(text.Rotation)) : text.Rotation + m.Rotation;
                text.Height *= s;
                break;
            case MText mtext when !IsPlanNormal(mtext.Normal):
                // Its direction and its normal turn with it; mirrored it would have to be read from behind.
                if (m.Mirror) throw new NotSupportedException("Transform is not supported for MText (tilted)");
                mtext.InsertPoint = m.Point(mtext.InsertPoint);
                mtext.AlignmentPoint = m.Vector(mtext.AlignmentPoint).Normalize();
                mtext.Normal = m.Vector(mtext.Normal).Normalize();
                mtext.Height *= s;
                mtext.RectangleWidth *= s;
                break;
            case MText mtext:
            {
                mtext.InsertPoint = m.Point(mtext.InsertPoint);
                var direction = m.Mirror ? ReadableAngle(m.Angle(mtext.Rotation)) : mtext.Rotation + m.Rotation;
                mtext.AlignmentPoint = new XYZ(Math.Cos(direction), Math.Sin(direction), 0);
                mtext.Height *= s;
                mtext.RectangleWidth *= s;
                break;
            }
            case Insert insert:
                // A mirror of a block reference: reflect(φ)·rot(r)·scale(x, y) =
                // rot(φ - r)·scale(x, -y), as the editor's mirror command does.
                if (insert.Attributes.Any()) throw new NotSupportedException("Transform is not supported for Insert (mirrored or with attributes)");
                insert.InsertPoint = m.Point(insert.InsertPoint);
                insert.Rotation = m.Angle(insert.Rotation);
                insert.XScale *= s; insert.YScale *= m.Mirror ? -s : s; insert.ZScale *= s;
                break;
            case Hatch hatch: TransformHatch(hatch, m); break;
            case Dimension dimension: TransformDimension(dimension, m); break;
            case MultiLeader multiLeader: TransformMultiLeader(multiLeader, m, textLocation, textRotation); break;
            case ModelerGeometry solid: PlaceSolid(solid, m); break;
            case Mesh mesh:
                for (int i = 0; i < mesh.Vertices.Count; i++) mesh.Vertices[i] = m.Point(mesh.Vertices[i]);
                // Seen from the other side, each face runs the other way round.
                if (m.Mirror) for (int i = 0; i < mesh.Faces.Count; i++) mesh.Faces[i] = Enumerable.Reverse(mesh.Faces[i]).ToArray();
                break;
            case PolyfaceMesh mesh:
                foreach (var vertex in mesh.Vertices) vertex.Location = m.Point(vertex.Location);
                break;
            case PolygonMesh mesh:
                foreach (var vertex in mesh.Vertices) vertex.Location = m.Point(vertex.Location);
                break;
            case MLine lines: TransformMLine(lines, m); break;
            case Viewport viewport: TransformViewport(viewport, m); break;
            default: throw new NotSupportedException($"Transform is not supported for {entity.GetType().Name}");
        }
    }

    // A corner of an MLINE keeps the way on (Direction), the way across (Miter)
    // and, for each of its lines, how far across it runs (the first parameter)
    // and where it starts and stops (the others).  The way across is kept on the
    // left of the way on: mirrored, a line is as far on the other side of it,
    // which is what a negative scale of the whole object means.
    private static void TransformMLine(MLine lines, Similarity m)
    {
        double s = m.Scale, side = m.Mirror ? -1 : 1;
        XYZ Turn(XYZ v) { var t = m.Vector(v); return t.GetLength() > 1e-12 ? t.Normalize() * v.GetLength() : v; }
        lines.StartPoint = m.Point(lines.StartPoint);
        lines.ScaleFactor *= s * side;
        foreach (var vertex in lines.Vertices)
        {
            vertex.Position = m.Point(vertex.Position);
            vertex.Direction = Turn(vertex.Direction);
            vertex.Miter = Turn(vertex.Miter) * side;
            foreach (var segment in vertex.Segments)
            {
                for (int i = 0; i < segment.Parameters.Count; i++) segment.Parameters[i] *= i == 0 ? s * side : s;
                for (int i = 0; i < segment.AreaFillParameters.Count; i++) segment.AreaFillParameters[i] *= s;
            }
        }
    }

    // A text direction turned to read left to right (in (-90, 90] degrees).
    private static double ReadableAngle(double angle)
    {
        var a = NormalizeAngle(angle);
        return a > Math.PI / 2 + 1e-9 && a <= 3 * Math.PI / 2 + 1e-9 ? a - Math.PI : a;
    }

    private static double NormalizeAngle(double angle)
    {
        angle %= 2 * Math.PI;
        return angle < 0 ? angle + 2 * Math.PI : angle;
    }

    private static void TransformHatch(Hatch hatch, Similarity m)
    {
        bool patterned = !hatch.IsSolid && hatch.Pattern.Lines.Count > 0;
        hatch.Elevation = m.Height(hatch.Elevation);
        double s = m.Scale;
        foreach (var path in hatch.Paths)
        {
            foreach (var edge in path.Edges)
            {
                switch (edge)
                {
                    case Hatch.BoundaryPath.Line line: line.Start = m.Point(line.Start); line.End = m.Point(line.End); break;
                    case Hatch.BoundaryPath.Arc arc:
                    {
                        // A clockwise edge stores its angles negated (AutoCAD; ACadSharp's
                        // own transform reads them so): turn the real angles, and a
                        // mirror makes the edge run the other way.
                        arc.Center = m.Point(arc.Center);
                        arc.Radius *= s;
                        double start = m.Angle(arc.CounterClockWise ? arc.StartAngle : -arc.StartAngle);
                        double end = m.Angle(arc.CounterClockWise ? arc.EndAngle : -arc.EndAngle);
                        arc.CounterClockWise ^= m.Mirror;
                        arc.StartAngle = arc.CounterClockWise ? start : -start;
                        arc.EndAngle = arc.CounterClockWise ? end : -end;
                        break;
                    }
                    case Hatch.BoundaryPath.Ellipse ellipseEdge:
                        // Parameters are measured from the (moved) major axis.  A
                        // mirror reverses them and the direction; with the negated
                        // storage of clockwise edges the stored values stay.
                        ellipseEdge.Center = m.Point(ellipseEdge.Center);
                        ellipseEdge.MajorAxisEndPoint = m.Vector(ellipseEdge.MajorAxisEndPoint);
                        ellipseEdge.CounterClockWise ^= m.Mirror;
                        break;
                    case Hatch.BoundaryPath.Spline splineEdge:
                        // Z of a spline edge control point is its weight.
                        for (int i = 0; i < splineEdge.ControlPoints.Count; i++)
                        {
                            var p = splineEdge.ControlPoints[i];
                            var q = m.Point(new XY(p.X, p.Y));
                            splineEdge.ControlPoints[i] = new XYZ(q.X, q.Y, p.Z);
                        }
                        for (int i = 0; i < splineEdge.FitPoints.Count; i++) splineEdge.FitPoints[i] = m.Point(splineEdge.FitPoints[i]);
                        splineEdge.StartTangent = m.Vector(splineEdge.StartTangent);
                        splineEdge.EndTangent = m.Vector(splineEdge.EndTangent);
                        break;
                    case Hatch.BoundaryPath.Polyline polyline:
                        // Z of a polyline path vertex is its bulge.
                        for (int i = 0; i < polyline.Vertices.Count; i++)
                        {
                            var v = polyline.Vertices[i];
                            var q = m.Point(new XY(v.X, v.Y));
                            polyline.Vertices[i] = new XYZ(q.X, q.Y, m.Mirror ? -v.Z : v.Z);
                        }
                        break;
                    default: throw new NotSupportedException($"Transform is not supported for hatch edge {edge.GetType().Name}");
                }
            }
        }
        for (int i = 0; i < hatch.SeedPoints.Count; i++) hatch.SeedPoints[i] = m.Point(hatch.SeedPoints[i]);
        if (patterned)
        {
            // Each pattern line family turns (a mirror reverses its angle): the
            // lines go through the moved base point, spaced by the moved offset;
            // the dashes run along the line from the base point as before.
            foreach (var line in hatch.Pattern.Lines)
            {
                line.Angle = m.Angle(line.Angle);
                line.BasePoint = m.Point(line.BasePoint);
                line.Offset = m.Vector(line.Offset);
                for (int i = 0; i < line.DashLengths.Count; i++) line.DashLengths[i] *= s;
            }
            // The PatternAngle/PatternScale setters rebuild the lines; set the values only.
            SetField(hatch, "_patternAngle", NormalizeAngle(m.Angle(hatch.PatternAngle)));
            SetField(hatch, "_patternScale", hatch.PatternScale * s);
        }
    }

    private static void SetField(object target, string name, object value)
    {
        var field = target.GetType().GetField(name, System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic)
            ?? throw new MissingFieldException(target.GetType().Name, name);
        field.SetValue(target, value);
    }

    // A dimension shows its stored measurement, so only its position and
    // direction may change; scaled or mirrored it would show a wrong value.
    private static void TransformDimension(Dimension dimension, Similarity m)
    {
        // An ordinate dimension measures along the drawing's axes from its
        // origin: turned or mirrored, its number would be wrong.
        var turn = NormalizeAngle(m.Rotation);
        if (dimension is DimensionOrdinate && (m.Mirror || Math.Min(turn, 2 * Math.PI - turn) > 1e-9))
            throw new NotSupportedException("Transform is not supported for Dimension (ordinate rotated)");
        var scaled = Math.Abs(m.Scale - 1) > 1e-9;
        var style = dimension.GetActiveDimensionStyle();
        // ACadSharp's IsAngular reads the type as flags (an ordinate or diameter
        // dimension counts as angular), so the angle kinds are named here; its
        // own measurement text is used only where that flag is right.
        var angular = dimension is DimensionAngular2Line || dimension is DimensionAngular3Pt;
        var oldText = scaled && !angular ? (dimension.IsAngular ? "" : dimension.GetMeasurementText(style)) : null;
        var oldValue = dimension.Measurement;
        foreach (var property in dimension.GetType().GetProperties())
        {
            if (property.PropertyType != typeof(XYZ) || !property.CanRead || !property.CanWrite || property.Name == nameof(Dimension.Normal)) continue;
            property.SetValue(dimension, m.Point((XYZ)property.GetValue(dimension)!));
        }
        // Mirrored, the measured direction is mirrored and the text stays readable.
        if (dimension is DimensionLinear linear) linear.Rotation = m.Angle(linear.Rotation);
        if (Math.Abs(dimension.TextRotation) > 1e-12 && !m.Mirror) dimension.TextRotation += m.Rotation;
        var block = dimension.Block;
        if (block == null) return;
        var document = dimension.Document;
        if (document != null && document.Entities.OfType<Dimension>().Count(d => ReferenceEquals(d.Block, block)) > 1)
            throw new NotSupportedException("Transform is not supported for Dimension (shared block)");
        foreach (var entity in block.Entities.ToList()) TransformEntity(entity, m);
        if (oldText != null) UpdateMeasurementText(dimension, style, oldText, oldValue);
    }

    // A scaled dimension shows its new length, as when AutoCAD regenerates it:
    // the number in its block text that is the old measurement becomes the new
    // one, in the same format (the style's own text, or the drawing's digits,
    // decimals and thousands commas).  A text override without "<>" stays, as
    // in AutoCAD; a number that cannot be found is refused, not left wrong.
    private static void UpdateMeasurementText(Dimension dimension, DimensionStyle style, string oldText, double oldValue)
    {
        if (!string.IsNullOrEmpty(dimension.Text) && !dimension.Text.Contains("<>")) return;
        if (style.AlternateUnitDimensioning)
            throw new NotSupportedException("Transform is not supported for Dimension (scaled with alternate units)");
        var texts = dimension.Block!.Entities.Where(e => e is MText || e is TextEntity).ToList();
        string Read(Entity e) => e is MText mt ? mt.Value : ((TextEntity)e).Value;
        void Write(Entity e, string value) { if (e is MText mt) mt.Value = value; else ((TextEntity)e).Value = value; }
        Regex Standalone(string token) => new Regex(@"(?<![\d.,])" + Regex.Escape(token) + @"(?![\d,]|\.\d)");
        var newText = oldText.Length > 0 ? dimension.GetMeasurementText(style) : "";
        var found = oldText.Length > 0 ? texts.SelectMany(e => Standalone(oldText).Matches(Read(e)).Select(x => (e, x))).ToList() : new();
        if (oldText.Length > 0 && found.Count == 1)
        {
            var (entity, match) = found[0];
            var value = Read(entity);
            Write(entity, value[..match.Index] + newText + value[(match.Index + match.Length)..]);
            return;
        }
        // The drawing's own format (e.g. "4,780"): the one number equal to the
        // old measurement at its decimals, rewritten at the same decimals.
        double before = style.ApplyRounding(oldValue) * style.LinearScaleFactor;
        double after = style.ApplyRounding(dimension.Measurement) * style.LinearScaleFactor;
        var number = new Regex(@"(?<![\d.,])(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?(?![\d,]|\.\d)");
        var candidates = texts.SelectMany(e => number.Matches(Read(e)).Where(x =>
        {
            var decimals = x.Groups[2].Success ? x.Groups[2].Length : 0;
            var parsed = double.Parse(x.Value.Replace(",", ""), CultureInfo.InvariantCulture);
            return Math.Abs(parsed - Math.Round(before, decimals)) <= 0.5 * Math.Pow(10, -decimals) + 1e-9;
        }).Select(x => (e, x))).ToList();
        if (candidates.Count != 1)
            throw new NotSupportedException("Transform is not supported for Dimension (measurement text not found)");
        var (target, token) = candidates[0];
        var places = token.Groups[2].Success ? token.Groups[2].Length : 0;
        var formatted = Math.Round(after, places).ToString((token.Groups[1].Value.Contains(',') ? "N" : "F") + places, CultureInfo.InvariantCulture);
        var text = Read(target);
        Write(target, text[..token.Index] + formatted + text[(token.Index + token.Length)..]);
    }

    private static void TransformMultiLeader(MultiLeader leader, Similarity m, XYZ? textLocation = null, double? textRotation = null)
    {
        var context = leader.ContextData;
        if (context.HasContentsBlock && m.Mirror)
            throw new NotSupportedException("Transform is not supported for MultiLeader (mirrored or with block content)");
        // Mirrored, the text stays readable (AutoCAD's MIRRTEXT 0) and keeps its
        // direction.  When the mirror turns the text direction around it goes
        // to the other side of the mirrored landing, its left and right
        // attachment swapped -- the mirror of the text box.  Upside down or at
        // a slant it goes where the editor shows it (textLocation), with its
        // attachment; without that place the save stops.
        var turnsAround = (m.Vector(context.Direction).Normalize() + context.Direction.Normalize()).GetLength() <= 1e-6;
        if (m.Mirror && !turnsAround && textLocation == null)
            throw new NotSupportedException("Transform is not supported for MultiLeader (mirrored upside down or at a slant)");
        double s = m.Scale;
        if (context.HasContentsBlock) TransformMultiLeaderBlock(leader, m);
        context.ContentBasePoint = m.Point(context.ContentBasePoint);
        context.TextLocation = m.Mirror && !turnsAround ? textLocation!.Value : m.Point(context.TextLocation);
        context.BasePoint = m.Point(context.BasePoint);
        if (m.Mirror && !turnsAround)
        {
            // The editor placed the text (and turned it, when a rotation came
            // with the mirror); its attachment is kept.
            if (textRotation.HasValue)
            {
                context.TextRotation = textRotation.Value;
                context.Direction = new XYZ(Math.Cos(textRotation.Value), Math.Sin(textRotation.Value), 0);
            }
        }
        else if (m.Mirror)
        {
            static TextAttachmentPointType Side(TextAttachmentPointType t) => t == TextAttachmentPointType.Left ? TextAttachmentPointType.Right : t == TextAttachmentPointType.Right ? TextAttachmentPointType.Left : t;
            static TextAlignmentType Align(TextAlignmentType t) => t == TextAlignmentType.Left ? TextAlignmentType.Right : t == TextAlignmentType.Right ? TextAlignmentType.Left : t;
            context.TextAttachmentPoint = Side(context.TextAttachmentPoint);
            leader.TextAttachmentPoint = Side(leader.TextAttachmentPoint);
            context.TextAlignment = Align(context.TextAlignment);
            leader.TextAlignment = Align(leader.TextAlignment);
        }
        else
        {
            context.Direction = m.Vector(context.Direction).Normalize();
            context.BaseDirection = m.Vector(context.BaseDirection).Normalize();
            context.BaseVertical = m.Vector(context.BaseVertical).Normalize();
            context.TextRotation += m.Rotation;
        }
        context.TextHeight *= s;
        context.ArrowheadSize *= s;
        context.LandingGap *= s;
        context.BoundaryWidth *= s;
        foreach (var root in context.LeaderRoots)
        {
            root.ConnectionPoint = m.Point(root.ConnectionPoint);
            root.Direction = m.Vector(root.Direction).Normalize();
            root.LandingDistance *= s;
            for (int i = 0; i < root.BreakStartEndPointsPairs.Count; i++)
                root.BreakStartEndPointsPairs[i] = new ACadSharp.Objects.MultiLeaderObjectContextData.StartEndPointPair(m.Point(root.BreakStartEndPointsPairs[i].StartPoint), m.Point(root.BreakStartEndPointsPairs[i].EndPoint));
            foreach (var line in root.Lines)
            {
                for (int i = 0; i < line.Points.Count; i++) line.Points[i] = m.Point(line.Points[i]);
                for (int i = 0; i < line.StartEndPoints.Count; i++)
                    line.StartEndPoints[i] = new ACadSharp.Objects.MultiLeaderObjectContextData.StartEndPointPair(m.Point(line.StartEndPoints[i].StartPoint), m.Point(line.StartEndPoints[i].EndPoint));
            }
        }
        leader.ArrowheadSize *= s;
        leader.LandingDistance *= s;
    }

    // Block content of a turned or scaled multileader (no mirror): its place,
    // rotation and scale, and the transform AutoCAD draws it with.  Which
    // triple of that matrix holds the translation depends on how it was read
    // (as for a move); its 3x3 part turns and scales with the content.
    private static void TransformMultiLeaderBlock(MultiLeader leader, Similarity m)
    {
        var context = leader.ContextData;
        var location = context.BlockContentLocation;
        var t = context.TransformationMatrix;
        bool Near(double a, double b) => Math.Abs(a - b) <= 1e-6 * Math.Max(1, Math.Abs(b));
        // A matrix without any translation (as ezdxf writes it) does not carry
        // the location; only its 3x3 part turns.
        var bare = t.M03 == 0 && t.M13 == 0 && t.M23 == 0 && t.M30 == 0 && t.M31 == 0 && t.M32 == 0;
        var columns = bare || (Near(t.M03, location.X) && Near(t.M13, location.Y) && Near(t.M23, location.Z));
        var rows = !columns && Near(t.M30, location.X) && Near(t.M31, location.Y) && Near(t.M32, location.Z);
        if (!columns && !rows)
            throw new NotSupportedException("Transform is not supported for MultiLeader (mirrored or with block content)");
        double[,] turn = { { m.A, m.C, 0 }, { m.B, m.D, 0 }, { 0, 0, m.Scale } };
        double[,] old = { { t.M00, t.M01, t.M02 }, { t.M10, t.M11, t.M12 }, { t.M20, t.M21, t.M22 } };
        var next = new double[3, 3];
        for (int i = 0; i < 3; i++)
            for (int j = 0; j < 3; j++)
                for (int k = 0; k < 3; k++)
                    next[i, j] += columns ? turn[i, k] * old[k, j] : old[i, k] * turn[j, k];
        t.M00 = next[0, 0]; t.M01 = next[0, 1]; t.M02 = next[0, 2];
        t.M10 = next[1, 0]; t.M11 = next[1, 1]; t.M12 = next[1, 2];
        t.M20 = next[2, 0]; t.M21 = next[2, 1]; t.M22 = next[2, 2];
        var moved = m.Point(location);
        if (bare) { }
        else if (columns) { t.M03 = moved.X; t.M13 = moved.Y; t.M23 = moved.Z; }
        else { t.M30 = moved.X; t.M31 = moved.Y; t.M32 = moved.Z; }
        context.TransformationMatrix = t;
        context.BlockContentLocation = moved;
        context.BlockContentRotation += m.Rotation;
        context.BlockContentScale = new XYZ(context.BlockContentScale.X * m.Scale, context.BlockContentScale.Y * m.Scale, context.BlockContentScale.Z * m.Scale);
        leader.BlockContentRotation += m.Rotation;
        leader.BlockContentScale = new XYZ(leader.BlockContentScale.X * m.Scale, leader.BlockContentScale.Y * m.Scale, leader.BlockContentScale.Z * m.Scale);
    }

    private static string? RestoreSourcePath;
    private static CadDocument? RestoreDocument;

    private static bool FromOpened(JsonElement op) => op.TryGetProperty("fromOpened", out var value) && value.ValueKind == JsonValueKind.True;

    // An object an earlier save deleted is no longer in this DWG: it is cloned
    // from the drawing as the editor opened it (--restore-from).
    private static Entity FindRestoredEntity(JsonElement op)
    {
        if (RestoreSourcePath == null) throw new InvalidDataException("restore source is required for fromOpened");
        if (RestoreDocument == null)
        {
            RestoreDocument = Read(RestoreSourcePath, new List<object>());
            AttachStoredAcis(RestoreDocument);
        }
        return FindCopySource(RestoreDocument, op, true);
    }

    // What a copy is made of: an object of the drawing, of the drawing as it was
    // opened ("fromOpened"), or of a block ("inBlock", out of an exploded reference).
    private static Entity FindCopySource(CadDocument document, JsonElement op, bool here = false)
    {
        if (!here && FromOpened(op)) return FindRestoredEntity(op);
        var raw = RequiredString(op, "copyOf");
        if (!op.TryGetProperty("inBlock", out var inBlock) || inBlock.ValueKind != JsonValueKind.True) return FindModelEntity(document, raw, op);
        if (!ulong.TryParse(NormalizeHandle(raw), NumberStyles.HexNumber, CultureInfo.InvariantCulture, out var handle))
            throw new InvalidDataException($"Invalid entity handle: {raw}");
        return document.BlockRecords.SelectMany(block => block.Entities).FirstOrDefault(x => x.Handle == handle)
            ?? throw new InvalidDataException($"entity not found in a block: {raw}");
    }

    // The copy of a model-space entity, added to model space.  A dimension gets
    // its own copy of its block, as every dimension owns one.
    private static Entity CopyEntity(CadDocument document, Entity source, BlockRecord? target = null)
    {
        var copy = (Entity)source.Clone();
        // Leader.Clone keeps the source's vertex list; the copy needs its own.
        if (source is Leader sourceLeader && copy is Leader copyLeader)
            copyLeader.Vertices = new List<XYZ>(sourceLeader.Vertices);
        if (source is Dimension sourceDimension && copy is Dimension copyDimension && sourceDimension.Block != null)
        {
            var block = new BlockRecord(NextAnonymousDimensionBlockName(document));
            foreach (var entity in sourceDimension.Block.Entities) block.Entities.Add((Entity)entity.Clone());
            document.BlockRecords.Add(block);
            copyDimension.Block = block;
        }
        CopyInfo(document, source, copy);
        (target ?? document.ModelSpace).Entities.Add(copy);
        if (source is Viewport sourceViewport && copy is Viewport copyViewport) FinishViewportCopy(document, sourceViewport, copyViewport, target ?? document.ModelSpace);
        return copy;
    }

    private static string NextAnonymousDimensionBlockName(CadDocument document)
    {
        var used = new HashSet<string>(document.BlockRecords.Select(b => b.Name), StringComparer.OrdinalIgnoreCase);
        for (int i = 1; ; i++)
        {
            var name = "*D" + i.ToString(CultureInfo.InvariantCulture);
            if (!used.Contains(name)) return name;
        }
    }

    // An ARC, CIRCLE, LWPOLYLINE, TEXT (and ATTRIB), INSERT, SOLID or HATCH keeps
    // its points in its own coordinate system (OCS), set by its normal with
    // AutoCAD's arbitrary axis rule.  With the normal (0, 0, -1) -- AutoCAD's
    // 3D mirror makes such objects -- the OCS x axis is the world's -x.  The
    // editor shows and sends world coordinates.
    private static XYZ? OcsNormalOf(Entity entity) => entity switch
    {
        Circle circle => circle.Normal,
        LwPolyline poly => poly.Normal,
        Polyline2D heavy => heavy.Normal,
        TextEntity text => text.Normal,
        Insert insert => insert.Normal,
        Solid solid => solid.Normal,
        Hatch hatch => hatch.Normal,
        _ => null,
    };

    private static void SetOcsNormal(Entity entity, XYZ normal)
    {
        switch (entity)
        {
            case Circle circle: circle.Normal = normal; break;
            case LwPolyline poly: poly.Normal = normal; break;
            case Polyline2D heavy: heavy.Normal = normal; break;
            case TextEntity text: text.Normal = normal; break;
            case Insert insert: insert.Normal = normal; break;
            case Solid solid: solid.Normal = normal; break;
            case Hatch hatch: hatch.Normal = normal; break;
        }
    }

    // A plan transform as the coordinates of a tilted plane see it, and that plane's
    // normal after it.  The plane turns (or is mirrored) about the vertical: what the
    // transform does within it is again a similarity, with a shift along the normal.
    private static (Similarity M, XYZ Normal) InPlane(Similarity m, XYZ normal)
    {
        var (x, y, z) = OcsAxes(normal);
        var (nx, ny, nz) = OcsAxes(m.Vector(z));
        XYZ ix = m.Vector(x), iy = m.Vector(y), shift = new XYZ(m.E, m.F, 0);
        return (new Similarity(ix.Dot(nx), ix.Dot(ny), iy.Dot(nx), iy.Dot(ny), shift.Dot(nx), shift.Dot(ny), shift.Dot(nz)), nz);
    }

    private static void ScaleThickness(Entity entity, double s)
    {
        switch (entity)
        {
            case Line line: line.Thickness *= s; break;
            case Circle circle: circle.Thickness *= s; break;
            case LwPolyline poly: poly.Thickness *= s; break;
            case Polyline2D heavy: heavy.Thickness *= s; break;
            case TextEntity text: text.Thickness *= s; break;
            case Solid solid: solid.Thickness *= s; break;
            case Point point: point.Thickness *= s; break;
        }
    }

    private static bool IsPlanNormal(XYZ n) => Math.Abs(n.X) <= 1e-9 && Math.Abs(n.Y) <= 1e-9 && n.Z > 0;
    private static bool IsFlippedNormal(XYZ n) => Math.Abs(n.X) <= 1e-9 && Math.Abs(n.Y) <= 1e-9 && n.Z < 0;

    private static (XYZ X, XYZ Y, XYZ Z) OcsAxes(XYZ normal)
    {
        var z = normal.Normalize();
        var x = (Math.Abs(z.X) < 1.0 / 64 && Math.Abs(z.Y) < 1.0 / 64 ? XYZ.Cross(XYZ.AxisY, z) : XYZ.Cross(XYZ.AxisZ, z)).Normalize();
        return (x, XYZ.Cross(z, x).Normalize(), z);
    }

    // A world point or vector in the OCS of `normal`, and back.  A plan object's
    // values are returned unchanged, bit for bit.
    private static XYZ ToOcs(XYZ v, XYZ normal)
    {
        if (IsPlanNormal(normal)) return v;
        var (x, y, z) = OcsAxes(normal);
        return new XYZ(v.Dot(x), v.Dot(y), v.Dot(z));
    }

    private static XYZ FromOcs(XYZ v, XYZ normal)
    {
        if (IsPlanNormal(normal)) return v;
        var (x, y, z) = OcsAxes(normal);
        return x * v.X + y * v.Y + z * v.Z;
    }

    // A tilted object's plan view is not its own shape: the editor cannot edit it.
    private static void RequireAxisNormal(XYZ normal, Entity entity, string action)
    {
        if (!IsPlanNormal(normal) && !IsFlippedNormal(normal))
            throw new NotSupportedException($"{action} is not supported for {entity.GetType().Name} (tilted)");
    }

    // An angle of the OCS x axis seen from above (the editor's), for a flipped
    // object: x runs the other way, so the angle is mirrored about the y axis.
    private static double FlipAngle(double angle) => NormalizeAngle(Math.PI - angle);

    private static void MoveHatch(Hatch hatch, XYZ delta)
    {
        var o = ToOcs(delta, hatch.Normal);
        var d = new XY(o.X, o.Y);
        var d3 = new XYZ(o.X, o.Y, 0);
        hatch.Elevation += o.Z;
        foreach (var path in hatch.Paths)
        {
            foreach (var edge in path.Edges)
            {
                switch (edge)
                {
                    case Hatch.BoundaryPath.Line line: line.Start += d; line.End += d; break;
                    case Hatch.BoundaryPath.Arc arc: arc.Center += d; break;
                    case Hatch.BoundaryPath.Ellipse ellipseEdge: ellipseEdge.Center += d; break;
                    case Hatch.BoundaryPath.Spline splineEdge:
                        // Z of a spline edge control point is its weight.
                        for (int i = 0; i < splineEdge.ControlPoints.Count; i++) splineEdge.ControlPoints[i] += d3;
                        for (int i = 0; i < splineEdge.FitPoints.Count; i++) splineEdge.FitPoints[i] += d;
                        break;
                    case Hatch.BoundaryPath.Polyline polyline:
                        // Z of a polyline path vertex is its bulge.
                        for (int i = 0; i < polyline.Vertices.Count; i++) polyline.Vertices[i] += d3;
                        break;
                    default: throw new NotSupportedException($"Move is not supported for hatch edge {edge.GetType().Name}");
                }
            }
        }
        for (int i = 0; i < hatch.SeedPoints.Count; i++) hatch.SeedPoints[i] += d;
        // The pattern lines start at their base points; they move with the boundary.
        foreach (var line in hatch.Pattern.Lines) line.BasePoint += d;
    }

    // Every definition point moves, and so does the dimension's own block: that
    // block is what AutoCAD draws.
    private static void MoveDimension(Dimension dimension, XYZ delta)
    {
        foreach (var property in dimension.GetType().GetProperties())
        {
            if (property.PropertyType != typeof(XYZ) || !property.CanRead || !property.CanWrite || property.Name == nameof(Dimension.Normal)) continue;
            property.SetValue(dimension, (XYZ)property.GetValue(dimension)! + delta);
        }
        var block = dimension.Block;
        if (block == null) return;
        var document = dimension.Document;
        if (document != null && document.Entities.OfType<Dimension>().Count(d => ReferenceEquals(d.Block, block)) > 1)
            throw new NotSupportedException("Move is not supported for a dimension whose block other dimensions share");
        foreach (var entity in block.Entities.ToList()) MoveEntity(entity, delta);
    }

    private static void MoveMultiLeader(MultiLeader leader, XYZ delta)
    {
        var context = leader.ContextData;
        var oldBlockLocation = context.BlockContentLocation;
        context.ContentBasePoint += delta;
        context.TextLocation += delta;
        context.BlockContentLocation += delta;
        context.BasePoint += delta;
        foreach (var root in context.LeaderRoots)
        {
            root.ConnectionPoint += delta;
            ShiftPairs(root.BreakStartEndPointsPairs, delta);
            foreach (var line in root.Lines)
            {
                for (int i = 0; i < line.Points.Count; i++) line.Points[i] += delta;
                ShiftPairs(line.StartEndPoints, delta);
            }
        }
        if (context.HasContentsBlock)
        {
            // The block content transform carries the content location as its
            // translation; which triple holds it depends on how it was read.
            var m = context.TransformationMatrix;
            bool Near(double a, double b) => Math.Abs(a - b) <= 1e-6 * Math.Max(1, Math.Abs(b));
            // A matrix without any translation (as ezdxf writes it) does not carry the location.
            if (m.M03 == 0 && m.M13 == 0 && m.M23 == 0 && m.M30 == 0 && m.M31 == 0 && m.M32 == 0) { }
            else if (Near(m.M03, oldBlockLocation.X) && Near(m.M13, oldBlockLocation.Y) && Near(m.M23, oldBlockLocation.Z))
            {
                m.M03 += delta.X; m.M13 += delta.Y; m.M23 += delta.Z;
            }
            else if (Near(m.M30, oldBlockLocation.X) && Near(m.M31, oldBlockLocation.Y) && Near(m.M32, oldBlockLocation.Z))
            {
                m.M30 += delta.X; m.M31 += delta.Y; m.M32 += delta.Z;
            }
            else throw new NotSupportedException("Move is not supported for a MULTILEADER whose block transform does not match its location");
            context.TransformationMatrix = m;
        }
    }

    private static void ShiftPairs(IList<ACadSharp.Objects.MultiLeaderObjectContextData.StartEndPointPair> pairs, XYZ delta)
    {
        for (int i = 0; i < pairs.Count; i++)
            pairs[i] = new ACadSharp.Objects.MultiLeaderObjectContextData.StartEndPointPair(pairs[i].StartPoint + delta, pairs[i].EndPoint + delta);
    }

    private static void ScaleHeight(Entity entity, double k)
    {
        XYZ Up(XYZ p) => new(p.X, p.Y, p.Z * k);
        switch (entity)
        {
            case Line line: line.StartPoint = Up(line.StartPoint); line.EndPoint = Up(line.EndPoint); break;
            case Circle circle: circle.Center = Up(circle.Center); break;
            case LwPolyline polyline: polyline.Elevation *= k; break;
            case Polyline2D polyline: polyline.Elevation *= k; break;
            case MText text: text.InsertPoint = Up(text.InsertPoint); break;
            case TextEntity text: text.InsertPoint = Up(text.InsertPoint); text.AlignmentPoint = Up(text.AlignmentPoint); break;
            case Insert insert: insert.InsertPoint = Up(insert.InsertPoint); break;
        }
    }

    private static void UpdateEntity(CadDocument document, Entity entity, JsonElement op)
    {
        entity.Layer = ResolveLayer(document, op);
        ApplyEntityDisplayProperties(document, entity, op);
        switch (entity)
        {
            case Line line:
            {
                // Seen from above, an end that slides along the line goes up or down with it.
                XYZ a = line.StartPoint, b = line.EndPoint;
                XYZ At(string name, XYZ old)
                {
                    if (!op.TryGetProperty(name, out _)) return old;
                    var p = ReadPoint(op, name);
                    double dx = b.X - a.X, dy = b.Y - a.Y, long2 = dx * dx + dy * dy;
                    if (a.Z == b.Z || long2 < 1e-18 || op.TryGetProperty("heightScale", out _)) return new XYZ(p.X, p.Y, old.Z);
                    double off = Math.Abs((p.X - a.X) * dy - (p.Y - a.Y) * dx) / Math.Sqrt(long2);
                    return new XYZ(p.X, p.Y, off > 1e-6 * Math.Sqrt(long2) ? old.Z : a.Z + (b.Z - a.Z) * ((p.X - a.X) * dx + (p.Y - a.Y) * dy) / long2);
                }
                line.StartPoint = At("start", a);
                line.EndPoint = At("end", b);
                break;
            }
            // Arc derives from Circle, so it must be matched first.  The editor's
            // values are seen from above (world); a flipped object keeps them in
            // its OCS, where x runs the other way.
            case Arc arc:
                RequireAxisNormal(arc.Normal, arc, "Update");
                if (op.TryGetProperty("center", out _)) arc.Center = ToOcs(ReadPlace(op, "center", FromOcs(arc.Center, arc.Normal)), arc.Normal);
                if (op.TryGetProperty("radius", out _)) arc.Radius = ReadDouble(op, "radius", arc.Radius);
                if (IsPlanNormal(arc.Normal))
                {
                    if (op.TryGetProperty("startAngle", out _)) arc.StartAngle = ReadDouble(op, "startAngle", arc.StartAngle);
                    if (op.TryGetProperty("endAngle", out _)) arc.EndAngle = ReadDouble(op, "endAngle", arc.EndAngle);
                }
                else
                {
                    // Seen from above, a flipped arc runs counter-clockwise from π - end to π - start.
                    double start = ReadDouble(op, "startAngle", FlipAngle(arc.EndAngle)), end = ReadDouble(op, "endAngle", FlipAngle(arc.StartAngle));
                    arc.StartAngle = FlipAngle(end);
                    arc.EndAngle = FlipAngle(start);
                }
                break;
            case Circle circle:
                RequireAxisNormal(circle.Normal, circle, "Update");
                if (op.TryGetProperty("center", out _)) circle.Center = ToOcs(ReadPlace(op, "center", FromOcs(circle.Center, circle.Normal)), circle.Normal);
                if (op.TryGetProperty("radius", out _)) circle.Radius = ReadDouble(op, "radius", circle.Radius);
                break;
            case LwPolyline poly:
                RequireAxisNormal(poly.Normal, poly, "Update");
                if (op.TryGetProperty("points", out var points))
                {
                    var flipped = IsFlippedNormal(poly.Normal);
                    var vertices = points.EnumerateArray()
                        .Select(x => new LwPolyline.Vertex(flipped ? -ReadDouble(x, 0) : ReadDouble(x, 0), ReadDouble(x, 1))).ToArray();
                    if (vertices.Length < 2) throw new InvalidDataException("update lwpolyline requires two points");
                    ApplyBulges(vertices, op, poly.Vertices.Select(x => x.Bulge).ToArray());
                    // Seen from above, each arc of a flipped polyline turns the other way.
                    if (flipped && op.TryGetProperty("bulges", out var sentBulges) && sentBulges.ValueKind == JsonValueKind.Array)
                        foreach (var vertex in vertices) vertex.Bulge = vertex.Bulge == 0 ? 0 : -vertex.Bulge;
                    CarryWidths(poly.Vertices.Select(v => (v.Location.X, v.Location.Y, v.StartWidth, v.EndWidth)).ToArray(), vertices);
                    poly.Vertices.Clear();
                    foreach (var vertex in vertices) poly.Vertices.Add(vertex);
                }
                if (op.TryGetProperty("closed", out var closed)) poly.IsClosed = closed.ValueKind == JsonValueKind.True;
                break;
            case Polyline2D heavy: UpdateHeavyPolyline(heavy, op); break;
            case Polyline3D heavy:
            {
                // Only the plan is edited: each vertex keeps its height, so none
                // may be added or taken away.
                var points3 = op.GetProperty("points");
                if (points3.GetArrayLength() != heavy.Vertices.Count) throw new NotSupportedException("Update is not supported for Polyline3D (vertex count)");
                var at = 0;
                foreach (var vertex in heavy.Vertices)
                {
                    vertex.Location = new XYZ(FiniteAt(points3[at], 0), FiniteAt(points3[at], 1), vertex.Location.Z);
                    at++;
                }
                break;
            }
            case TextEntity text:
                if (op.TryGetProperty("text", out var value)) text.Value = value.GetString() ?? string.Empty;
                PlaceTextSeenFromAbove(text, op.TryGetProperty("insert", out _) ? ReadPlace(op, "insert", FromOcs(text.InsertPoint, text.Normal)) : FromOcs(text.InsertPoint, text.Normal),
                    op.TryGetProperty("rotation", out _) ? ReadDouble(op, "rotation", text.Rotation) : null, ReadDouble(op, "height", text.Height));
                if (op.TryGetProperty("widthFactor", out _)) text.WidthFactor = ReadDouble(op, "widthFactor", text.WidthFactor);
                if (op.TryGetProperty("obliqueAngle", out _)) text.ObliqueAngle = ReadDouble(op, "obliqueAngle", text.ObliqueAngle);
                ApplyTextStyle(document, text, op);
                break;
            case MText mtext:
                // Facing away from the plan an MTEXT reads mirrored, and the editor
                // places it by its attachment as if it did not.
                if (!IsPlanNormal(mtext.Normal)) throw new NotSupportedException("Update is not supported for MText (tilted)");
                if (op.TryGetProperty("text", out var mvalue)) mtext.Value = mvalue.GetString() ?? string.Empty;
                if (op.TryGetProperty("insert", out _)) mtext.InsertPoint = ReadPlace(op, "insert", mtext.InsertPoint);
                if (op.TryGetProperty("height", out _)) mtext.Height = ReadDouble(op, "height", mtext.Height);
                // An MTEXT keeps its rotation as the direction of its x axis (DXF 11).
                if (op.TryGetProperty("rotation", out _))
                {
                    var turn = ReadDouble(op, "rotation", mtext.Rotation);
                    mtext.AlignmentPoint = new XYZ(Math.Cos(turn), Math.Sin(turn), 0);
                }
                ApplyTextStyle(document, mtext, op);
                break;
            case Insert insert when !IsPlanNormal(insert.Normal) && !IsFlippedNormal(insert.Normal):
                TransformEntity(insert, TiltedInsertEdit(insert, op));
                break;
            case Insert insert:
            {
                var previous = insert.InsertPoint;
                double rotation = insert.Rotation, xs = insert.XScale, ys = insert.YScale, zs = insert.ZScale;
                if (op.TryGetProperty("rotation", out _)) rotation = InsertRotationSeenFromAbove(insert, ReadDouble(op, "rotation", insert.Rotation));
                if (op.TryGetProperty("scale", out var scale) && scale.ValueKind == JsonValueKind.Array)
                {
                    if (scale.GetArrayLength() > 0) xs = InsertXScaleSeenFromAbove(insert, ReadDouble(scale, 0));
                    if (scale.GetArrayLength() > 1) ys = ReadDouble(scale, 1);
                    if (scale.GetArrayLength() > 2) zs = ReadDouble(scale, 2);
                }
                var turned = Math.Abs(rotation - insert.Rotation) > 1e-9 || Math.Abs(xs - insert.XScale) > 1e-9 ||
                             Math.Abs(ys - insert.YScale) > 1e-9 || Math.Abs(zs - insert.ZScale) > 1e-9;
                var placed = op.TryGetProperty("attributes", out var placedAttributes) && placedAttributes.ValueKind == JsonValueKind.Array;
                if (insert.Attributes.Any() && turned && !placed)
                    throw new NotSupportedException("rotating or scaling an INSERT with attributes is not supported");
                if (op.TryGetProperty("insert", out _)) insert.InsertPoint = ToOcs(ReadPlace(op, "insert", FromOcs(insert.InsertPoint, insert.Normal)), insert.Normal);
                insert.Rotation = rotation;
                insert.XScale = xs;
                insert.YScale = ys;
                insert.ZScale = zs;
                // Attributes are separate entities placed in world space: they move
                // with the block, and go where the editor shows them (with their
                // edited values) when it sends them.
                if (insert.Attributes.Any() && placed) PlaceAttributes(insert, null, placedAttributes);
                else MoveAttributes(insert, FromOcs(insert.InsertPoint - previous, insert.Normal));
                break;
            }
            case Viewport viewport: SetViewport(document, viewport, op); break;
            case Dimension dimension:
                if (!IsPlanNormal(dimension.Normal)) throw new NotSupportedException($"Update is not supported for {entity.GetType().Name} (tilted)");
                UpdateDimension(dimension, document, op);
                break;
            default: throw new NotSupportedException($"Update is not supported for {entity.GetType().Name}");
        }
    }

    // The line widths of a polyline's old vertices on its new ones: the width of
    // the vertex that was at the same place; a new point takes its predecessor's.
    private static void CarryWidths((double X, double Y, double Start, double End)[] old, LwPolyline.Vertex[] next)
    {
        if (old.Length == 0 || old.All(v => v.Start == 0 && v.End == 0)) return;
        for (var i = 0; i < next.Length; i++)
        {
            var (x, y) = (next[i].Location.X, next[i].Location.Y);
            var from = next.Length == old.Length ? i : Array.FindIndex(old, v => Math.Abs(v.X - x) <= 1e-6 && Math.Abs(v.Y - y) <= 1e-6);
            if (from >= 0) { next[i].StartWidth = old[from].Start; next[i].EndWidth = old[from].End; }
            else next[i].StartWidth = next[i].EndWidth = i > 0 ? next[i - 1].EndWidth : old[0].Start;
        }
    }

    // Whether the op leaves the outline as it is (only the layer or colour changed).
    private static bool SameOutline(Polyline2D poly, JsonElement op)
    {
        if (op.TryGetProperty("closed", out var closed) && closed.ValueKind == JsonValueKind.True != poly.IsClosed) return false;
        if (!op.TryGetProperty("points", out var points)) return true;
        if (points.GetArrayLength() != poly.Vertices.Count()) return false;
        var flip = IsFlippedNormal(poly.Normal) ? -1 : 1;
        var i = 0;
        foreach (var vertex in poly.Vertices)
        {
            var point = points[i];
            if (Math.Abs(ReadDouble(point, 0) * flip - vertex.Location.X) > 1e-9 || Math.Abs(ReadDouble(point, 1) - vertex.Location.Y) > 1e-9) return false;
            if (op.TryGetProperty("bulges", out var bulges) && bulges.ValueKind == JsonValueKind.Array && bulges.GetArrayLength() > i &&
                Math.Abs(ReadDouble(bulges, i) * flip - vertex.Bulge) > 1e-9) return false;
            i++;
        }
        return true;
    }

    // New vertices for an old POLYLINE.  The VERTEX objects are kept as far as
    // they go (their handles and layers stay); a line width follows its point.
    private static void UpdateHeavyPolyline(Polyline2D poly, JsonElement op)
    {
        RequireAxisNormal(poly.Normal, poly, "Update");
        if (SameOutline(poly, op)) return;
        if ((poly.Flags & (PolylineFlags.CurveFit | PolylineFlags.SplineFit)) != 0 || poly.SmoothSurface != SmoothSurfaceType.NoSmooth)
            throw new NotSupportedException("Update is not supported for Polyline2D (curve fit)");
        if (op.TryGetProperty("points", out var points))
        {
            var flipped = IsFlippedNormal(poly.Normal);
            var next = points.EnumerateArray().Select(x => new LwPolyline.Vertex(flipped ? -FiniteAt(x, 0) : FiniteAt(x, 0), FiniteAt(x, 1))).ToArray();
            if (next.Length < 2) throw new InvalidDataException("update polyline requires two points");
            var old = poly.Vertices.Select(v => (v.Location, v.Bulge, v.StartWidth, v.EndWidth)).ToArray();
            ApplyBulges(next, op, old.Select(v => v.Bulge).ToArray());
            if (flipped && op.TryGetProperty("bulges", out var sent) && sent.ValueKind == JsonValueKind.Array)
                foreach (var vertex in next) vertex.Bulge = vertex.Bulge == 0 ? 0 : -vertex.Bulge;
            CarryWidths(old.Select(v => (v.Location.X, v.Location.Y, v.StartWidth, v.EndWidth)).ToArray(), next);
            var kept = poly.Vertices.ToList();
            for (var i = kept.Count - 1; i >= next.Length; i--) poly.Vertices.Remove(kept[i]);
            var z = kept[0].Location.Z;
            for (var i = 0; i < next.Length; i++)
            {
                var vertex = i < kept.Count ? kept[i] : new Vertex2D();
                vertex.Location = new XYZ(next[i].Location.X, next[i].Location.Y, z);
                vertex.Bulge = next[i].Bulge;
                vertex.StartWidth = next[i].StartWidth;
                vertex.EndWidth = next[i].EndWidth;
                if (i < kept.Count) continue;
                vertex.Layer = poly.Layer;
                poly.Vertices.Add(vertex);
            }
        }
        // IsClosed of ACadSharp also sets the mesh bit; a plain polyline has only bit 1.
        if (op.TryGetProperty("closed", out var closed))
            poly.Flags = closed.ValueKind == JsonValueKind.True
                ? poly.Flags | PolylineFlags.ClosedPolylineOrClosedPolygonMeshInM
                : poly.Flags & ~(PolylineFlags.ClosedPolylineOrClosedPolygonMeshInM | PolylineFlags.ClosedPolygonMeshInN);
    }

    // Puts a TEXT (or ATTRIB) at the insertion point, rotation and height the
    // editor shows.  AutoCAD places justified text by its alignment point
    // (DXF 11), so that point keeps its place on the text: it turns and scales
    // with the text around the insertion point.
    private static void PlaceText(TextEntity text, XYZ insert, double rotation, double height)
    {
        if (text.HorizontalAlignment != TextHorizontalAlignment.Left ||
            text.VerticalAlignment != TextVerticalAlignmentType.Baseline)
        {
            var offset = text.AlignmentPoint - text.InsertPoint;
            var k = text.Height > 0 && height > 0 ? height / text.Height : 1;
            double c = Math.Cos(rotation - text.Rotation) * k, s = Math.Sin(rotation - text.Rotation) * k;
            text.AlignmentPoint = new XYZ(insert.X + c * offset.X - s * offset.Y, insert.Y + s * offset.X + c * offset.Y, insert.Z + offset.Z);
        }
        text.InsertPoint = insert;
        text.Rotation = rotation;
        text.Height = height;
    }

    // The attributes of a rotated, scaled or mirrored INSERT, where the editor
    // shows them ("attributes": insert, rotation, height).  Each is found by
    // its handle, for a copy by the handle of the source's attribute at the
    // same place, else by its tag when that is unique.  An attribute the
    // editor did not place is refused rather than left where it was.
    private static void PlaceAttributes(Insert insert, Insert? source, JsonElement placed)
    {
        var entries = placed.ValueKind == JsonValueKind.Array ? placed.EnumerateArray().ToList() : new List<JsonElement>();
        var attributes = insert.Attributes.ToList();
        var sourceAttributes = source?.Attributes.ToList();
        var used = new HashSet<int>();
        string EntryHandle(JsonElement entry, string name) =>
            entry.TryGetProperty(name, out var h) && h.ValueKind == JsonValueKind.String ? NormalizeHandle(h.GetString()) : "";
        for (var i = 0; i < attributes.Count; i++)
        {
            var attribute = attributes[i];
            var own = attribute.Handle != 0 ? NormalizeHandle(attribute.Handle.ToString("X")) : "";
            var from = sourceAttributes != null && i < sourceAttributes.Count ? NormalizeHandle(sourceAttributes[i].Handle.ToString("X")) : "";
            var found = Enumerable.Range(0, entries.Count).FirstOrDefault(j => !used.Contains(j) &&
                ((own.Length > 0 && EntryHandle(entries[j], "handle") == own) || (from.Length > 0 && EntryHandle(entries[j], "sourceHandle") == from)), -1);
            if (found < 0 && attributes.Count(a => string.Equals(a.Tag, attribute.Tag, StringComparison.OrdinalIgnoreCase)) == 1)
            {
                var tagged = Enumerable.Range(0, entries.Count).Where(j => !used.Contains(j) &&
                    entries[j].TryGetProperty("tag", out var tag) && string.Equals(tag.GetString(), attribute.Tag, StringComparison.OrdinalIgnoreCase)).ToList();
                if (tagged.Count == 1) found = tagged[0];
            }
            if (found < 0) throw new NotSupportedException("Transform is not supported for Insert (attributes not placed)");
            used.Add(found);
            var entry = entries[found];
            PlaceTextSeenFromAbove(attribute, ReadPoint(entry, "insert"), entry.TryGetProperty("rotation", out _) ? ReadDouble(entry, "rotation", 0) : null,
                ReadDouble(entry, "height", attribute.Height));
            // An edited value; a multiline attribute keeps its text in an MTEXT
            // the editor does not show, so its value is not changed here.
            if (entry.TryGetProperty("text", out var text) && text.ValueKind == JsonValueKind.String && text.GetString() != attribute.Value)
            {
                if (attribute.AttributeType != AttributeType.SingleLine)
                    throw new NotSupportedException("Update is not supported for AttributeEntity (multiline value)");
                attribute.Value = text.GetString() ?? string.Empty;
            }
        }
    }

    // `delta` is a world move; each attribute keeps its points in its own OCS.
    private static void MoveAttributes(Insert insert, XYZ delta)
    {
        foreach (var attribute in insert.Attributes)
        {
            var d = ToOcs(delta, attribute.Normal);
            attribute.InsertPoint += d;
            attribute.AlignmentPoint += d;
        }
    }

    // A copy ("copyOf") clones the source INSERT so attribute values and XData stay;
    // otherwise a fresh INSERT of the named block is created.
    // What an edit does to a block reference in a tilted plane: the editor keeps the
    // reference's own rotation and scales and shows where it stands seen from above, so
    // the new ones tell how it was turned, scaled or mirrored on the plan.
    private static Similarity TiltedInsertEdit(Insert insert, JsonElement op)
    {
        double rotation = ReadDouble(op, "rotation", insert.Rotation), xs = insert.XScale, ys = insert.YScale;
        if (op.TryGetProperty("scale", out var scale) && scale.ValueKind == JsonValueKind.Array && scale.GetArrayLength() > 1)
            (xs, ys) = (ReadDouble(scale, 0), ReadDouble(scale, 1));
        double kx = xs / insert.XScale, ky = ys / insert.YScale;
        if (!double.IsFinite(kx) || !double.IsFinite(ky) || Math.Abs(Math.Abs(kx) - Math.Abs(ky)) > 1e-9 * Math.Abs(kx))
            throw new NotSupportedException("Update is not supported for Insert (tilted)");
        double c = Math.Cos(rotation), s = Math.Sin(rotation), c0 = Math.Cos(insert.Rotation), s0 = Math.Sin(insert.Rotation);
        double a = kx * c * c0 + ky * s * s0, b = kx * s * c0 - ky * c * s0, cc = kx * c * s0 - ky * s * c0, d = kx * s * s0 + ky * c * c0;
        if (Math.Abs(a - 1) < 1e-12 && Math.Abs(d - 1) < 1e-12 && Math.Abs(b) < 1e-12 && Math.Abs(cc) < 1e-12) (a, b, cc, d) = (1, 0, 0, 1);
        var from = FromOcs(insert.InsertPoint, insert.Normal);
        var to = op.TryGetProperty("insert", out _) ? ReadPoint(op, "insert") : from;
        return new Similarity(a, b, cc, d, to.X - (a * from.X + cc * from.Y), to.Y - (b * from.X + d * from.Y));
    }

    private static Insert CreateInsert(CadDocument document, JsonElement op)
    {
        var copyOf = op.TryGetProperty("copyOf", out var copyProperty) ? copyProperty.GetString() : null;
        var fresh = string.IsNullOrEmpty(copyOf);
        Insert insert;
        if (!fresh)
        {
            var source = FindCopySource(document, op) as Insert
                ?? throw new InvalidDataException($"copy source is not an INSERT: {copyOf}");
            insert = (Insert)source.Clone();
        }
        else
        {
            var name = RequiredString(op, "blockName");
            var block = document.BlockRecords.FirstOrDefault(x => string.Equals(x.Name, name, StringComparison.OrdinalIgnoreCase))
                ?? throw new InvalidDataException($"block not found: {name}");
            insert = new Insert(block);
        }
        // A copy keeps its source's normal: the editor's placement is seen from above.
        if (!IsPlanNormal(insert.Normal) && !IsFlippedNormal(insert.Normal))
        {
            TransformEntity(insert, TiltedInsertEdit(insert, op));
            return insert;
        }
        var previous = insert.InsertPoint;
        var rotation = op.TryGetProperty("rotation", out _) ? InsertRotationSeenFromAbove(insert, ReadDouble(op, "rotation", insert.Rotation)) : insert.Rotation;
        double xs = insert.XScale, ys = insert.YScale, zs = insert.ZScale;
        if (op.TryGetProperty("scale", out var scale) && scale.ValueKind == JsonValueKind.Array)
        {
            if (scale.GetArrayLength() > 0) xs = InsertXScaleSeenFromAbove(insert, ReadDouble(scale, 0));
            if (scale.GetArrayLength() > 1) ys = ReadDouble(scale, 1);
            if (scale.GetArrayLength() > 2) zs = ReadDouble(scale, 2);
        }
        var turned = Math.Abs(rotation - insert.Rotation) > 1e-9 || Math.Abs(xs - insert.XScale) > 1e-9 ||
                     Math.Abs(ys - insert.YScale) > 1e-9 || Math.Abs(zs - insert.ZScale) > 1e-9;
        var placed = op.TryGetProperty("attributes", out var placedAttributes) && placedAttributes.ValueKind == JsonValueKind.Array;
        if (!fresh && insert.Attributes.Any() && turned && !placed)
            throw new NotSupportedException("rotating or scaling a copied INSERT with attributes is not supported");
        insert.InsertPoint = ToOcs(ReadPlace(op, "insert", FromOcs(insert.InsertPoint, insert.Normal)), insert.Normal);
        insert.Rotation = rotation;
        insert.XScale = xs;
        insert.YScale = ys;
        insert.ZScale = zs;
        if (fresh)
        {
            // new Insert(block) builds the attributes at the origin; place them with the insert.
            var transform = insert.GetTransform();
            foreach (var attribute in insert.Attributes) attribute.ApplyTransform(transform);
            return insert;
        }
        if (insert.Attributes.Any() && placed) PlaceAttributes(insert, (Insert)FindCopySource(document, op), placedAttributes);
        else MoveAttributes(insert, FromOcs(insert.InsertPoint - previous, insert.Normal));
        return insert;
    }

    // Seen from above, a flipped block reference (normal down) at rotation r with
    // x scale x is the block mirrored: rotation -r and x scale -x.  These turn
    // the editor's rotation and x scale back; a plan one's are kept as sent.
    private static double InsertRotationSeenFromAbove(Insert insert, double rotation) =>
        IsFlippedNormal(insert.Normal) ? NormalizeAngle(-rotation) : rotation;

    private static double InsertXScaleSeenFromAbove(Insert insert, double xscale) =>
        IsFlippedNormal(insert.Normal) ? -xscale : xscale;

    // PlaceText for the insertion point and rotation the editor shows (seen from
    // above); a flipped text keeps them in its OCS.  No rotation keeps the text's.
    private static void PlaceTextSeenFromAbove(TextEntity text, XYZ insert, double? rotation, double height)
    {
        RequireAxisNormal(text.Normal, text, "Update");
        if (IsPlanNormal(text.Normal))
        {
            PlaceText(text, insert, rotation ?? text.Rotation, height);
            return;
        }
        PlaceText(text, ToOcs(insert, text.Normal), rotation is double r ? FlipAngle(r) : text.Rotation, height);
    }

    private static Dimension CreateDimension(CadDocument document, JsonElement op)
    {
        var kind = op.TryGetProperty("dimensionKind", out var k) ? (k.GetString() ?? "aligned") : "aligned";
        Dimension dimension = kind.ToLowerInvariant() switch
        {
            "linear" => new DimensionLinear(),
            "angular" => new DimensionAngular3Pt(),
            "radius" => new DimensionRadius(),
            "diameter" => new DimensionDiameter(),
            _ => new DimensionAligned(),
        };
        UpdateDimension(dimension, document, op);
        return dimension;
    }

    private static void UpdateDimension(Dimension dimension, CadDocument document, JsonElement op)
    {
        dimension.DefinitionPoint = ReadPoint(op, "definitionPoint");
        switch (dimension)
        {
            case DimensionAligned aligned:
                aligned.FirstPoint = ReadPoint(op, "firstPoint");
                aligned.SecondPoint = ReadPoint(op, "secondPoint");
                if (aligned is DimensionLinear linear) { if (op.TryGetProperty("rotation", out _)) linear.Rotation = ReadDouble(op, "rotation", 0); }
                else if (op.TryGetProperty("rotation", out _)) aligned.ExtLineRotation = ReadDouble(op, "rotation", 0);
                break;
            case DimensionAngular3Pt angular:
                angular.AngleVertex = ReadPoint(op, "vertex");
                angular.FirstPoint = ReadPoint(op, "firstPoint");
                angular.SecondPoint = ReadPoint(op, "secondPoint");
                break;
            case DimensionRadius radius: radius.AngleVertex = ReadPoint(op, "vertex"); break;
            case DimensionDiameter diameter: diameter.AngleVertex = ReadPoint(op, "vertex"); break;
            default: throw new NotSupportedException($"Update is not supported for {dimension.GetType().Name}");
        }
        if (op.TryGetProperty("textPosition", out _))
        {
            dimension.TextMiddlePoint = ReadPoint(op, "textPosition");
            dimension.IsTextUserDefinedLocation = true;
        }
        if (op.TryGetProperty("overrideText", out var text) && text.ValueKind == JsonValueKind.String)
            dimension.Text = MTextValue(text.GetString() ?? string.Empty);
        dimension.Layer = ResolveLayer(document, op);
        dimension.Style = ResolveDimensionStyle(document, op);
    }

    private static string DimensionKind(Dimension dimension) => dimension switch
    {
        DimensionLinear => "linear",
        DimensionAligned => "aligned",
        DimensionRadius => "radius",
        DimensionDiameter => "diameter",
        _ => "angular",
    };

    // Builds the dimension's own block.  The editor sends what it shows ("picture"):
    // lines, arcs, arrow heads and the number with its place, turn and height, so
    // the file shows the dimension exactly as it was drawn.
    private static void BuildDimensionBlock(CadDocument document, Dimension dimension, JsonElement op)
    {
        dimension.UpdateBlock();
        if (!op.TryGetProperty("picture", out var picture) || picture.ValueKind != JsonValueKind.Object) return;
        var block = dimension.Block ?? throw new InvalidDataException("the dimension has no block");
        block.Entities.Clear();
        var colors = picture.TryGetProperty("colors", out var c) ? c : default;
        Color Of(string part, short fallback) => PictureColor(colors, part, fallback);
        Color lineColor = Of("line", 7), extensionColor = Of("ext", 7), textColor = Of("text", 3);
        double[][] Rows(string name) => picture.TryGetProperty(name, out var list) && list.ValueKind == JsonValueKind.Array
            ? list.EnumerateArray().Select(row => row.EnumerateArray().Select((_, i) => FiniteAt(row, i)).ToArray()).ToArray() : [];
        foreach (var q in Rows("points"))
            block.Entities.Add(new Point(new XYZ(q[0], q[1], 0)) { Layer = document.Layers.FirstOrDefault(l => string.Equals(l.Name, "Defpoints", StringComparison.OrdinalIgnoreCase)) ?? Layer.Defpoints });
        foreach (var q in Rows("lines"))
            block.Entities.Add(new Line(new XYZ(q[0], q[1], 0), new XYZ(q[2], q[3], 0)) { Color = q[4] > 0 ? extensionColor : lineColor });
        foreach (var q in Rows("arcs"))
        {
            if (!(q[2] > 0)) throw new InvalidDataException("invalid dimension arc");
            block.Entities.Add(new Arc { Center = new XYZ(q[0], q[1], 0), Radius = q[2], StartAngle = NormalizeAngle(q[3]), EndAngle = NormalizeAngle(q[4]), Color = lineColor });
        }
        if (picture.TryGetProperty("heads", out var heads) && heads.ValueKind == JsonValueKind.Array)
            foreach (var head in heads.EnumerateArray())
            {
                XYZ At(int i) => new(FiniteAt(head[i], 0), FiniteAt(head[i], 1), 0);
                block.Entities.Add(new Solid { FirstCorner = At(0), SecondCorner = At(1), ThirdCorner = At(2), FourthCorner = At(2), Color = lineColor });
            }
        // A filled dot is a ring as wide as its radius.
        foreach (var q in Rows("dots"))
        {
            var dot = new LwPolyline { IsClosed = true, ConstantWidth = q[2], Color = lineColor };
            dot.Vertices.Add(new LwPolyline.Vertex(new XY(q[0] - q[2] / 2, q[1])) { Bulge = 1 });
            dot.Vertices.Add(new LwPolyline.Vertex(new XY(q[0] + q[2] / 2, q[1])) { Bulge = 1 });
            block.Entities.Add(dot);
        }
        if (picture.TryGetProperty("text", out var number) && number.ValueKind == JsonValueKind.Object)
        {
            var at = ReadPoint(number, "at");
            var turn = ReadDouble(number, "rotation", 0);
            dimension.TextMiddlePoint = at;
            dimension.AttachmentPoint = AttachmentPointType.MiddleCenter;
            // The number of a radius or diameter is where the user put it.
            dimension.IsTextUserDefinedLocation = dimension is DimensionRadius or DimensionDiameter;
            block.Entities.Add(new MText
            {
                Value = MTextValue(number.TryGetProperty("value", out var value) ? value.GetString() ?? string.Empty : string.Empty),
                InsertPoint = at, AttachmentPoint = AttachmentPointType.MiddleCenter, AlignmentPoint = new XYZ(Math.Cos(turn), Math.Sin(turn), 0),
                Height = Math.Max(0.0001, ReadDouble(number, "height", 2.5)), Color = textColor, Style = dimension.Style.Style,
            });
        }
    }

    // Plain text as an MTEXT value: its own control characters are escaped, and the
    // signs that not every font and code page has are written as AutoCAD writes them.
    private static string MTextValue(string text) => text.Replace("\\", "\\\\").Replace("{", "\\{").Replace("}", "\\}")
        .Replace("Ø", "%%c").Replace("°", "%%d").Replace("±", "%%p").Replace("\r\n", "\\P").Replace("\n", "\\P");

    private static Color PictureColor(JsonElement colors, string part, short fallback)
    {
        if (colors.ValueKind != JsonValueKind.Object || !colors.TryGetProperty(part, out var value) || value.ValueKind != JsonValueKind.Object) return new Color(fallback);
        if (value.TryGetProperty("trueColor", out var rgb) && rgb.ValueKind == JsonValueKind.Number && rgb.TryGetUInt32(out var number)) return ColorFromRgb(number);
        return new Color((short)ReadInt(value, "aci", fallback));
    }

    // The dimension style of an op.  A style the drawing has keeps its values, as the
    // dimensions and leaders using it do: other values go to the next free name
    // (CBL_DIMSTYLE, CBL_DIMSTYLE_2 ...).
    private static DimensionStyle ResolveDimensionStyle(CadDocument document, JsonElement op)
    {
        const string own = "CBL_DIMSTYLE";
        var name = SafeName(op.TryGetProperty("dimensionStyle", out var styleName) ? styleName.GetString() ?? own : own);
        DimensionStyle? Named(string n) => document.DimensionStyles.FirstOrDefault(x => string.Equals(x.Name, n, StringComparison.OrdinalIgnoreCase));
        if (!name.StartsWith(own, StringComparison.OrdinalIgnoreCase) && Named(name) is { } existing) return existing;

        var colors = op.TryGetProperty("picture", out var picture) && picture.ValueKind == JsonValueKind.Object && picture.TryGetProperty("colors", out var c) ? c : default;
        // Styles keep an index colour: older DWG versions have no other.
        Color Index(string part, string field, short fallback)
        {
            var color = colors.ValueKind == JsonValueKind.Object ? PictureColor(colors, part, fallback) : new Color((short)ReadInt(op, field, fallback));
            return color.IsTrueColor ? new Color(color.GetApproxIndex()) : color;
        }
        var height = Math.Max(0.0001, ReadDouble(op, "textHeight", 20));
        var arrow = Math.Max(0, ReadDouble(op, "arrowSize", height * 0.55));
        var arrowType = op.TryGetProperty("arrowType", out var a) && a.ValueKind == JsonValueKind.String ? a.GetString() : "filled";
        var suffix = op.TryGetProperty("suffix", out var u) && u.ValueKind == JsonValueKind.String ? u.GetString() ?? "" : "";
        var precision = (short)Math.Clamp(ReadInt(op, "precision", 0), 0, 8);
        var factor = ReadDouble(op, "linearScale", 1);
        var textStyle = op.TryGetProperty("textStyle", out var t) && t.ValueKind == JsonValueKind.String
            ? document.TextStyles.FirstOrDefault(x => string.Equals(x.Name, t.GetString(), StringComparison.OrdinalIgnoreCase)) : null;
        Color line = Index("line", "lineColor", 7), extension = Index("ext", "extensionColor", 7), number = Index("text", "textColor", 3);

        void Fill(DimensionStyle style)
        {
            style.TextHeight = height;
            style.ArrowSize = arrowType == "none" ? 0 : arrow;
            style.TickSize = arrowType == "tick" ? arrow / 2 : 0;
            style.DimensionLineGap = height * 0.3;
            style.ExtensionLineOffset = height * 0.25;
            style.ExtensionLineExtension = height * 0.4;
            style.CenterMarkSize = 0;
            style.ScaleFactor = 1;
            style.LinearScaleFactor = factor;
            style.DecimalPlaces = precision;
            style.AngularDecimalPlaces = (short)Math.Max((int)precision, 1);
            style.AngularZeroHandling = AngularZeroHandling.SupressTrailingZeroes;
            style.ZeroHandling = ZeroHandling.SuppressZeroFeetAndInches;
            // The Windows number format writes 12,000 with its comma.
            style.LinearUnitFormat = LinearUnitFormat.WindowsDesktop;
            style.PostFix = suffix.Length > 0 ? "<>" + suffix : "<>";
            style.TextVerticalAlignment = DimensionTextVerticalAlignment.Above;
            style.TextHorizontalAlignment = DimensionTextHorizontalAlignment.Centered;
            style.TextInsideHorizontal = false;
            style.TextOutsideHorizontal = false;
            style.TextInsideExtensions = true;
            style.DimensionLineColor = line;
            style.ExtensionLineColor = extension;
            style.TextColor = number;
            if (textStyle != null) style.Style = textStyle;
        }
        static bool Near(double x, double y) => Math.Abs(x - y) <= 1e-6 * Math.Max(1, Math.Max(Math.Abs(x), Math.Abs(y)));
        // Leaders use only the sizes, so they take any style with the same ones.
        var sizesOnly = !op.TryGetProperty("dimensionKind", out _);
        bool Same(DimensionStyle style)
        {
            if (!Near(style.TextHeight, height) || !Near(style.ArrowSize, arrowType == "none" ? 0 : arrow)) return false;
            return sizesOnly || Near(style.TickSize, arrowType == "tick" ? arrow / 2 : 0) && Near(style.LinearScaleFactor, factor) && style.DecimalPlaces == precision &&
                style.LinearUnitFormat == LinearUnitFormat.WindowsDesktop && (style.PostFix ?? "<>") == (suffix.Length > 0 ? "<>" + suffix : "<>") &&
                style.DimensionLineColor.Equals(line) && style.ExtensionLineColor.Equals(extension) && style.TextColor.Equals(number);
        }
        for (var i = 1; ; i++)
        {
            var candidate = i == 1 ? name : $"{name}_{i}";
            var style = Named(candidate);
            if (style == null)
            {
                style = new DimensionStyle(candidate);
                Fill(style);
                document.DimensionStyles.Add(style);
                return style;
            }
            if (Same(style)) return style;
        }
    }

    // The same style with its sizes times `scale` (DIMSCALE): one the drawing has from
    // an earlier scaling, or a new one.
    private static DimensionStyle ScaledDimensionStyle(CadDocument document, DimensionStyle style, double scale)
    {
        var properties = typeof(DimensionStyle).GetProperties(BindingFlags.Public | BindingFlags.Instance | BindingFlags.DeclaredOnly)
            .Where(p => p.CanRead && p.GetSetMethod() != null && p.GetIndexParameters().Length == 0 && p.Name != nameof(DimensionStyle.ScaleFactor)).ToList();
        var factor = (style.ScaleFactor > 0 ? style.ScaleFactor : 1) * scale;
        bool Same(DimensionStyle other) => Math.Abs(other.ScaleFactor - factor) <= 1e-6 * factor && properties.All(p => Equals(p.GetValue(other), p.GetValue(style)));
        var name = Regex.Replace(style.Name, "_S[0-9]+$", "");
        DimensionStyle? Named(string n) => document.DimensionStyles.FirstOrDefault(x => string.Equals(x.Name, n, StringComparison.OrdinalIgnoreCase));
        if (Named(name) is { } first && Same(first)) return first;
        for (var i = 1; ; i++)
        {
            var candidate = $"{name}_S{i}";
            if (Named(candidate) is { } found)
            {
                if (Same(found)) return found;
                continue;
            }
            var made = new DimensionStyle(candidate);
            foreach (var property in properties) property.SetValue(made, property.GetValue(style));
            made.ScaleFactor = factor;
            document.DimensionStyles.Add(made);
            ScaledStyles.Add(candidate);
            return made;
        }
    }

    private static void ApplyTextStyle(CadDocument? document, Entity entity, JsonElement op)
    {
        if (document == null || !op.TryGetProperty("textStyle", out var styleValue)) return;
        var name = styleValue.GetString();
        if (string.IsNullOrWhiteSpace(name)) return;
        var style = document.TextStyles.FirstOrDefault(x => string.Equals(x.Name, name, StringComparison.OrdinalIgnoreCase));
        if (style == null) return;
        switch (entity)
        {
            case TextEntity text: text.Style = style; break;
            case MText mtext: mtext.Style = style; break;
        }
    }

    private static void SyncTextStyle(CadDocument document, JsonElement op)
    {
        var rawHandle = op.TryGetProperty("handle", out var h) ? h.GetString() : null;
        if (string.IsNullOrWhiteSpace(rawHandle)) return;
        TextStyle? style = null;
        if (!string.IsNullOrWhiteSpace(rawHandle) && ulong.TryParse(rawHandle.Replace("0x", "", StringComparison.OrdinalIgnoreCase), NumberStyles.HexNumber, CultureInfo.InvariantCulture, out var handle))
            style = document.TextStyles.FirstOrDefault(x => x.Handle == handle);
        style ??= document.TextStyles.FirstOrDefault(x => string.Equals(x.Name, op.TryGetProperty("name", out var n) ? n.GetString() : null, StringComparison.OrdinalIgnoreCase));
        if (style == null) return;
        if (op.TryGetProperty("name", out var name) && !string.IsNullOrWhiteSpace(name.GetString()) && !string.Equals(name.GetString(), TextStyle.DefaultName, StringComparison.OrdinalIgnoreCase) && !string.Equals(style.Name, name.GetString(), StringComparison.Ordinal))
            style.Name = name.GetString()!;
        if (op.TryGetProperty("fontFile", out var font)) style.Filename = font.GetString() ?? string.Empty;
        if (op.TryGetProperty("bigFontFile", out var big)) style.BigFontFilename = big.GetString() ?? string.Empty;
        if (op.TryGetProperty("fixedHeight", out var height)) style.Height = height.GetDouble();
        if (op.TryGetProperty("widthFactor", out var width)) style.Width = width.GetDouble();
        if (op.TryGetProperty("obliqueAngle", out var oblique)) style.ObliqueAngle = oblique.GetDouble();
        if (op.TryGetProperty("flags", out var flags)) style.Flags = (StyleFlags)flags.GetInt32();
    }

    private static Layer ResolveLayer(CadDocument document, JsonElement op)
    {
        var name = SafeName(op.TryGetProperty("layer", out var layer) ? layer.GetString() ?? "0" : "0");
        var result = document.Layers.FirstOrDefault(x => x.Name == name);
        if (result != null) return result;
        var aci = ReadInt(op, "color", 7);
        // 0/256 are entity BYBLOCK/BYLAYER values, not valid layer colors.
        // A newly created layer needs a concrete ACI color.
        if (aci <= 0 || aci >= 256) aci = 7;
        result = new Layer(name) { Color = new Color((short)aci) };
        document.Layers.Add(result);
        return result;
    }

    private static string SafeName(string value) => string.IsNullOrWhiteSpace(value) ? "CBL_LOCAL_LAYER" : value.Trim()[..Math.Min(255, value.Trim().Length)];

    // The layer, colour, linetype and lineweight in an op's "properties", if any.
    private static void ApplyProperties(CadDocument document, Entity entity, JsonElement op)
    {
        if (!op.TryGetProperty("properties", out var look) || look.ValueKind != JsonValueKind.Object) return;
        if (look.TryGetProperty("layer", out _)) entity.Layer = ResolveLayer(document, look);
        ApplyEntityDisplayProperties(document, entity, look);
        if (entity is Dimension numbered && look.TryGetProperty("dimensionText", out var number) && number.ValueKind == JsonValueKind.String)
        {
            // A text of its own instead of the measured value, in the record and in what is seen.
            var texts = numbered.Block?.Entities.Where(e => e is MText or TextEntity).ToList();
            if (texts is not { Count: 1 }) throw new NotSupportedException("Update is not supported for Dimension (text of several parts)");
            var value = MTextValue(number.GetString() ?? string.Empty);
            numbered.Text = value;
            if (texts[0] is MText shown) shown.Value = value;
            else ((TextEntity)texts[0]).Value = (number.GetString() ?? string.Empty).Replace("\r", string.Empty).Replace('\n', ' ');
        }
        if (entity is MultiLeader leader && look.TryGetProperty("leaderText", out var label) && label.ValueKind == JsonValueKind.String)
        {
            // Another text, where the editor shows it: it keeps the side its leader meets.
            var context = leader.ContextData;
            if (!context.HasTextContents) throw new NotSupportedException("Update is not supported for MultiLeader (without text)");
            context.TextLabel = MTextValue(label.GetString() ?? string.Empty);
            if (look.TryGetProperty("leaderTextAt", out _))
            {
                var at = ReadPoint(look, "leaderTextAt");
                context.TextLocation = new XYZ(at.X, at.Y, context.TextLocation.Z);
            }
        }
        if (entity is MultiLeader tagged && look.TryGetProperty("leaderAttributes", out var tags) && tags.ValueKind == JsonValueKind.Object)
            // The texts of its block, by the attribute definition they fill in.
            foreach (var tag in tags.EnumerateObject())
            {
                var shown = tagged.BlockAttributes.FirstOrDefault(a => a.AttributeDefinition != null && string.Equals(a.AttributeDefinition.Handle.ToString("X"), tag.Name, StringComparison.OrdinalIgnoreCase))
                    ?? throw new NotSupportedException("Update is not supported for MultiLeader (unknown block attribute)");
                shown.Text = tag.Value.GetString() ?? string.Empty;
            }
        if (entity is MultiLeader colored && look.TryGetProperty("aci", out _))
        {
            // Its lines, text and block take the new colour instead of one of their own.
            colored.LineColor = colored.TextColor = colored.BlockContentColor = Color.ByBlock;
            colored.ContextData.TextColor = colored.ContextData.BlockContentColor = Color.ByBlock;
            colored.PropertyOverrideFlags |= MultiLeaderPropertyOverrideFlags.LineColor | MultiLeaderPropertyOverrideFlags.TextColor | MultiLeaderPropertyOverrideFlags.BlockContentColor;
        }
        // What is seen of a dimension is its block: its parts take the layer, colour and lineweight
        // too, as when AutoCAD draws the dimension anew (its definition points stay on Defpoints).
        if (entity is Dimension { Block: not null } dimension)
            foreach (var part in dimension.Block.Entities)
            {
                if (look.TryGetProperty("layer", out _) && !string.Equals(part.Layer?.Name, "Defpoints", StringComparison.OrdinalIgnoreCase) && part.Layer?.Name != "0")
                    part.Layer = entity.Layer;
                if (look.TryGetProperty("aci", out _)) part.Color = entity.Color;
                if (look.TryGetProperty("lineweight", out _)) part.LineWeight = entity.LineWeight;
            }
    }

    private static void ApplyEntityDisplayProperties(CadDocument document, Entity entity, JsonElement op)
    {
        if (op.TryGetProperty("trueColor", out var trueColor) &&
            trueColor.ValueKind == JsonValueKind.Number && trueColor.TryGetUInt32(out var rgb))
        {
            entity.Color = ColorFromRgb(rgb);
        }
        else if (op.TryGetProperty("aci", out _) || op.TryGetProperty("color", out _))
        {
            entity.Color = new Color((short)ReadInt(op, op.TryGetProperty("aci", out _) ? "aci" : "color", 256));
        }

        if (op.TryGetProperty("linetype", out var lineTypeValue) && lineTypeValue.ValueKind == JsonValueKind.String)
        {
            var name = CanonicalLineTypeName(lineTypeValue.GetString());
            if (!string.IsNullOrWhiteSpace(name)) entity.LineType = ResolveLineType(document, name);
        }

        if (op.TryGetProperty("lineweight", out var lineWeightValue))
        {
            var raw = lineWeightValue.ValueKind == JsonValueKind.String ? lineWeightValue.GetString() ?? string.Empty : lineWeightValue.ToString();
            if (Enum.TryParse<LineWeightType>(raw, true, out var parsed)) entity.LineWeight = parsed;
            else if (int.TryParse(raw, NumberStyles.Integer, CultureInfo.InvariantCulture, out var numeric)) entity.LineWeight = (LineWeightType)numeric;
        }
        ApplyInfo(document, entity, op);
    }

    // Ops carry true colour like DXF group 420 (0xRRGGBB); ACadSharp's
    // Color.FromTrueColor takes its own little-endian 0xBBGGRR value.
    private static Color ColorFromRgb(uint rgb) =>
        new Color((byte)((rgb >> 16) & 0xFF), (byte)((rgb >> 8) & 0xFF), (byte)(rgb & 0xFF));

    // Metadata reports true colour in the same 0xRRGGBB order, because the
    // editor shows it and sends it back unchanged in update ops.
    private static int? RgbOf(Color color)
    {
        if (!color.IsTrueColor) return null;
        var rgb = color.GetTrueColorRgb();
        return rgb[0] << 16 | rgb[1] << 8 | rgb[2];
    }

    private static string CanonicalLineTypeName(string? raw)
    {
        var value = (raw ?? string.Empty).Trim();
        var key = new string(value.ToUpperInvariant().Where(char.IsLetterOrDigit).ToArray());
        return key switch
        {
            "SOLID" or "CONTINUOUS" or "CONTINUE" or "실선" => "Continuous",
            "BYLAYER" or "LAYER" => "ByLayer",
            "BYBLOCK" or "BLOCK" => "ByBlock",
            _ => value,
        };
    }

    private static string RequiredString(JsonElement obj, string name) => obj.TryGetProperty(name, out var value) && value.ValueKind == JsonValueKind.String && !string.IsNullOrWhiteSpace(value.GetString()) ? value.GetString()! : throw new InvalidDataException($"{name} is required");
    private static bool ReadBool(JsonElement obj, string name) => obj.TryGetProperty(name, out var value) && value.ValueKind == JsonValueKind.True;
    private static int ReadInt(JsonElement obj, string name, int fallback) => obj.TryGetProperty(name, out var value) && value.TryGetInt32(out var result) ? result : fallback;
    private static double ReadDouble(JsonElement obj, string name, double fallback) => obj.TryGetProperty(name, out var value) && value.TryGetDouble(out var result) && double.IsFinite(result) ? result : fallback;
    private static double ReadDouble(JsonElement value, int index) => value.ValueKind == JsonValueKind.Array && value.GetArrayLength() > index && value[index].TryGetDouble(out var result) ? result : throw new InvalidDataException("invalid point");
    // A point the editor moved in plan: it stays at its height.
    private static XYZ ReadPlace(JsonElement obj, string name, XYZ old) { var p = ReadPoint(obj, name); return new XYZ(p.X, p.Y, old.Z); }
    private static XYZ ReadPoint(JsonElement obj, string name) { var value = obj.GetProperty(name); return new XYZ(ReadDouble(value, 0), ReadDouble(value, 1), value.ValueKind == JsonValueKind.Array && value.GetArrayLength() > 2 ? ReadDouble(value, 2) : 0); }

    // "bulges" holds one bulge per vertex (arc segment to the next vertex).  Clients
    // that send only points keep the entity's existing bulges when the vertex count
    // is unchanged, so an update never flattens arc segments it did not mention.
    private static void ApplyBulges(LwPolyline.Vertex[] vertices, JsonElement op, double[]? existing)
    {
        if (op.TryGetProperty("bulges", out var bulges) && bulges.ValueKind == JsonValueKind.Array)
        {
            if (bulges.GetArrayLength() != vertices.Length)
                throw new InvalidDataException("lwpolyline bulges must match the point count");
            for (var i = 0; i < vertices.Length; i++)
            {
                var bulge = ReadDouble(bulges, i);
                if (!double.IsFinite(bulge)) throw new InvalidDataException("invalid lwpolyline bulge");
                vertices[i].Bulge = bulge;
            }
            return;
        }
        if (existing != null && existing.Length == vertices.Length)
            for (var i = 0; i < vertices.Length; i++) vertices[i].Bulge = existing[i];
    }

    private static CadDocument Read(string path, List<object> notifications)
    {
        var readNotifications = new List<object>();
        var document = ReadOnce(path, readNotifications, false);
        if (DwgReader.MisdeclaredUtf8Strings > 0)
        {
            // Hangul strings stored as UTF-8 under the drawing's code page show
            // that an older pipeline saved it (acadsharp-misdeclared-utf8.patch).
            // Read it again taking every valid UTF-8 string as UTF-8, so
            // "900×400" does not come out as "900횞400".  A save writes them in
            // the code page; the open API reports the count.
            readNotifications.Clear();
            document = ReadOnce(path, readNotifications, true);
        }
        notifications.AddRange(readNotifications);
        if (DwgReader.MisdeclaredUtf8Strings > 0)
            notifications.Add(new { phase = "read", type = "Warning", Message = $"Misdeclared UTF-8 strings read: {DwgReader.MisdeclaredUtf8Strings}", exception = (string?)null });
        // Some converters write a code page index ACadSharp does not list
        // (45); it reads such strings as UTF-8 and leaves CodePage null, so
        // the DXF (open) and DWG (save) writers threw.  Use the Korean code
        // page, as for new drawings; \U+XXXX covers anything outside it.
        if (string.IsNullOrWhiteSpace(document.Header.CodePage)) document.Header.CodePage = "kcs5601";
        return document;
    }

    // R2013+ drawings keep REGION/3DSOLID/BODY ACIS data in the AcDs data
    // section; ACadSharp reads that section but leaves the entities without
    // it, so the AC1018 writer refused ("has no ACIS payload").  Give each
    // entity its stored SAB, which the patched writer stores as version 2
    // (acadsharp-region-sab.patch).  Data in any other form is not attached,
    // so such a drawing is still refused rather than written wrong.
    private static int AttachStoredAcis(CadDocument document)
    {
        if (document.DataStorage == null) return 0;
        static bool IsSab(byte[] data) => data.AsSpan().StartsWith("ACIS BinaryFile"u8) || data.AsSpan().StartsWith("ASM BinaryFile"u8);
        var attached = 0;
        foreach (var geometry in document.ModelSpace.Entities.OfType<ModelerGeometry>()
                     .Concat(document.BlockRecords.SelectMany(block => block.Entities.OfType<ModelerGeometry>())).Distinct())
        {
            // What stands with the entity itself is then an empty body (programs
            // with the ODA libraries write one): such solids were not shown, and
            // saved as nothing.
            if (document.DataStorage.TryGetDataByHandle(geometry.Handle, out var data) && data != null && IsSab(data))
            {
                geometry.ReplaceAcisData(data);
                attached++;
            }
        }
        return attached;
    }

    private static CadDocument ReadOnce(string path, List<object> notifications, bool preferUtf8)
    {
        NotificationEventHandler callback = (_, e) => notifications.Add(new { phase = "read", type = e.NotificationType.ToString(), e.Message, exception = e.Exception?.ToString() });
        DwgReader.ResetMisdeclaredUtf8Strings();
        DwgReader.PreferMisdeclaredUtf8 = preferUtf8;
        try { return DwgReader.Read(path, callback); }
        finally { DwgReader.PreferMisdeclaredUtf8 = false; }
    }

    private static FileStream AcquireLock(string path, TimeSpan timeout)
    {
        var deadline = DateTime.UtcNow + timeout;
        while (true)
        {
            try { return new FileStream(path, FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None); }
            catch (IOException) when (DateTime.UtcNow < deadline) { Thread.Sleep(250); }
        }
    }

    private static bool TryParseVersion(string name, out ACadVersion version)
    {
        version = name.ToUpperInvariant() switch
        {
            "AC1018" or "AC2004" => ACadVersion.AC1018,
            _ => ACadVersion.Unknown
        };
        return version != ACadVersion.Unknown;
    }

    private static string Sha256(string path)
    {
        using var stream = File.OpenRead(path);
        return Convert.ToHexString(SHA256.HashData(stream)).ToLowerInvariant();
    }

    private static SnapshotData Snapshot(CadDocument document)
    {
        var counts = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
        var texts = new List<string>();
        var regions = new List<object>();
        var model = 0;
        foreach (var entity in document.ModelSpace.Entities) { Add(entity, counts, texts, regions); model++; }
        var blocks = 0;
        foreach (var block in document.BlockRecords)
        {
            if (block.Name.StartsWith("*Model", StringComparison.OrdinalIgnoreCase) || block.Name.StartsWith("*Paper", StringComparison.OrdinalIgnoreCase)) continue;
            blocks++;
            foreach (var entity in block.Entities) Add(entity, counts, texts, regions);
        }
        // Keep the same semantic fields for TEXT and MTEXT that the metadata
        // manifest uses.  The old abbreviated projection only emitted text
        // and type, which made a reader-side TEXT/MTEXT representation change
        // look like a source text loss and could not validate position,
        // rotation, or height.
        var modelSpaceRecords = new List<object>();
        AddMetadata(document.ModelSpace.Entities, "ModelSpace", modelSpaceRecords);
        foreach (var sheet in SheetsOf(document)) AddMetadata(sheet.Entities, $"sheet:{sheet.Name}", modelSpaceRecords);
        var layerRecords = document.Layers
            .Select(x => new { name = x.Name, handle = x.Handle.ToString("X"), owner = x.Owner?.Handle.ToString("X") })
            .OrderBy(x => x.name, StringComparer.Ordinal)
            .ToArray();
        var textStyles = document.TextStyles
            .Select(x => new { name = x.Name, filename = x.Filename, bigFontFilename = x.BigFontFilename })
            .OrderBy(x => x.name, StringComparer.Ordinal)
            .ToArray();
        return new SnapshotData(model, blocks, counts, texts.Distinct(StringComparer.Ordinal).OrderBy(x => x, StringComparer.Ordinal).ToArray(), layerRecords.Select(x => x.name).ToArray(), layerRecords, textStyles, regions, modelSpaceRecords.ToArray());
    }

    private static void Add(Entity entity, Dictionary<string, int> counts, List<string> texts, List<object> regions)
    {
        var name = entity.GetType().Name;
        counts[name] = counts.TryGetValue(name, out var n) ? n + 1 : 1;
        if (entity is TextEntity text) texts.Add(text.Value ?? string.Empty);
        if (entity is MText mtext) texts.Add(mtext.Value ?? string.Empty);
        if (entity is Region region) regions.Add(new { handle = region.Handle.ToString("X"), rawBytes = region.RawAcisData?.Length ?? 0, rawSha256 = region.RawAcisData is null ? null : Convert.ToHexString(SHA256.HashData(region.RawAcisData)).ToLowerInvariant(), dataBytes = region.AcisData?.Length ?? 0, dataSha256 = region.AcisData is null ? null : Convert.ToHexString(SHA256.HashData(region.AcisData)).ToLowerInvariant(), blockSizes = region.RawAcisBlocks.Select(x => x.Length).ToArray() });
    }

    private static int Fail(string message) { Console.Error.WriteLine(message); return 2; }
    private static void TryDelete(string path) { try { if (File.Exists(path)) File.Delete(path); } catch { } }

    private sealed record SnapshotData(int ModelSpace, int BlockDefinitions, Dictionary<string, int> Counts, string[] Texts, string[] Layers, object[] LayerRecords, object[] TextStyles, List<object> Regions, object[] ModelSpaceEntities)
    {
        public int EntityTotal => Counts.Values.Sum();
    }
}
