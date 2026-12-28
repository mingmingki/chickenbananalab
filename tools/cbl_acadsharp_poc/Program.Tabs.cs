using System.Reflection;
using System.Text.Json;
using ACadSharp;
using ACadSharp.Entities;
using ACadSharp.Objects;
using ACadSharp.Tables;
using CSMath;

namespace CblAcadSharpPoc;

// The tabs of the sheets: new ones, their names and paper, and taking them away.
internal static partial class Program
{
    private static Layout LayoutOf(CadDocument document, JsonElement op) =>
        document.Layouts!.First(x => x.IsPaperSpace && ReferenceEquals(x.AssociatedBlock, SpaceOf(document, op)));

    private static string FreeLayoutName(CadDocument document, JsonElement op, Layout? self)
    {
        var name = RequiredString(op, "name").Trim();
        if (name.Length is 0 or > 255 || name.IndexOfAny("<>/\\\":;?*|,=`".ToCharArray()) >= 0 || name.Any(char.IsControl)) throw new InvalidDataException($"layout name not allowed: {name}");
        if (document.Layouts!.Any(x => !ReferenceEquals(x, self) && string.Equals(x.Name, name, StringComparison.OrdinalIgnoreCase))) throw new InvalidDataException($"layout name taken: {name}");
        return name;
    }

    // A new sheet, empty but for the frame every sheet has.  "like": the sheet whose page
    // setup it takes.
    private static object AddLayout(CadDocument document, JsonElement op)
    {
        if (document.Layouts == null) throw new InvalidDataException("no layouts in this drawing");
        var name = FreeLayoutName(document, op, null);
        int number = 0;
        while (document.BlockRecords.Contains(BlockRecord.PaperSpaceName + number)) number++;
        var layout = new Layout(name, BlockRecord.PaperSpaceName + number);
        foreach (var frame in layout.AssociatedBlock.Entities.OfType<Viewport>().ToList()) layout.AssociatedBlock.Entities.Remove(frame);
        if (op.TryGetProperty("like", out var like) && like.ValueKind == JsonValueKind.String)
        {
            var from = document.Layouts.FirstOrDefault(x => x.IsPaperSpace && string.Equals(x.AssociatedBlock?.Name, like.GetString(), StringComparison.OrdinalIgnoreCase))
                ?? throw new InvalidDataException($"sheet not found: {like.GetString()}");
            // Numbers, texts and flags of the page setup; what points to other objects stays out.
            foreach (var property in typeof(Layout).GetProperties(BindingFlags.Public | BindingFlags.Instance))
            {
                if (property.Name is nameof(Layout.Name) or nameof(Layout.Handle) or nameof(Layout.TabOrder) or nameof(Layout.ShadePlotIDHandle)
                    || property.SetMethod?.IsPublic != true || property.GetIndexParameters().Length > 0
                    || !(property.PropertyType.IsValueType || property.PropertyType == typeof(string))) continue;
                property.SetValue(layout, property.GetValue(from));
            }
            layout.AssociatedBlock.Units = from.AssociatedBlock.Units;
        }
        SetPaper(layout, op);
        layout.TabOrder = document.Layouts.Max(x => x.TabOrder) + 1;
        document.Layouts.Add(layout);
        EnsureSheetFrame(layout.AssociatedBlock);
        return new { type = "add_layout", block = layout.AssociatedBlock.Name, name = layout.Name };
    }

    // The sheet a new drawing starts with, as the editor shows it before the first save.
    private static void FirstSheet(CadDocument document)
    {
        var layout = document.Layouts!.First(x => x.IsPaperSpace);
        string before = layout.Name;
        layout.Name = "배치1";
        CurrentTab(document, before, layout.Name);
        foreach (var frame in layout.AssociatedBlock.Entities.OfType<Viewport>().ToList()) layout.AssociatedBlock.Entities.Remove(frame);
        SetPaper(layout, 420, 297);
        EnsureSheetFrame(layout.AssociatedBlock);
    }

    // "paper": [width, height] in millimetres.  The page setup becomes that of the PDF
    // printer every AutoCAD has: the names of papers belong to a printer.
    private static void SetPaper(Layout layout, JsonElement op)
    {
        if (!op.TryGetProperty("paper", out var paper) || paper.ValueKind != JsonValueKind.Array) return;
        var size = paper.EnumerateArray().Select(x => x.GetDouble()).ToArray();
        if (size.Length != 2 || size.Any(x => !(x >= 50 && x <= 5000))) throw new InvalidDataException("paper without a size");
        SetPaper(layout, size[0], size[1]);
    }

    private static void SetPaper(Layout layout, double width, double height)
    {
        double small = Math.Min(width, height);
        var series = small switch { 841 => "A0", 594 => "A1", 420 => "A2", 297 => "A3", 210 => "A4", _ => null };
        layout.SystemPrinterName = "DWG To PDF.pc3";
        layout.PaperSize = series == null ? FormattableString.Invariant($"UserDefinedMetric ({width:F2} x {height:F2}MM)") : FormattableString.Invariant($"ISO_full_bleed_{series}_({width:F2}_x_{height:F2}_MM)");
        layout.PaperUnits = PlotPaperUnits.Millimeters;
        layout.PaperRotation = PlotRotation.NoRotation;
        layout.PaperWidth = width; layout.PaperHeight = height;
        layout.UnprintableMargin = new PaperMargin(0, 0, 0, 0);
        layout.PlotOriginX = 0; layout.PlotOriginY = 0; layout.PaperImageOriginX = 0; layout.PaperImageOriginY = 0;
        layout.PlotType = PlotType.LayoutInformation;
        layout.NumeratorScale = 1; layout.DenominatorScale = 1; layout.StandardScale = 1; layout.ScaledFit = (ScaledType)16;
        layout.MinLimits = new XY(0, 0); layout.MaxLimits = new XY(width, height);
    }

    // A new name, or other paper.
    private static object UpdateLayout(CadDocument document, JsonElement op)
    {
        var layout = LayoutOf(document, op);
        if (op.TryGetProperty("name", out _))
        {
            string before = layout.Name, name = FreeLayoutName(document, op, layout);
            if (!string.Equals(before, name, StringComparison.Ordinal))
            {
                // Its place in the list of layouts goes by the name, in capitals or not.
                if (string.Equals(before, name, StringComparison.OrdinalIgnoreCase)) layout.Name = name + "\u0001";
                layout.Name = name;
                CurrentTab(document, before, name);
            }
        }
        SetPaper(layout, op);
        return new { type = "update_layout", block = layout.AssociatedBlock.Name, name = layout.Name };
    }

    // Takes a sheet away with everything on it.  One sheet always stays; if the drawing's
    // own paper space goes, the next sheet takes its place ("moved": its block's old name).
    private static object DeleteLayout(CadDocument document, JsonElement op)
    {
        var layout = LayoutOf(document, op);
        var next = document.Layouts!.Where(x => x.IsPaperSpace && !ReferenceEquals(x, layout) && x.AssociatedBlock != null).OrderBy(x => x.TabOrder).FirstOrDefault()
            ?? throw new InvalidDataException("last layout");
        string name = layout.Name, block = layout.AssociatedBlock.Name;
        string? moved = null;
        if (ReferenceEquals(layout.AssociatedBlock, document.PaperSpace))
        {
            moved = next.AssociatedBlock.Name;
            document.BlockRecords.SwapPaperSpace(next.AssociatedBlock);
        }
        var gone = layout.AssociatedBlock;
        foreach (var entity in gone.Entities.ToList()) gone.Entities.Remove(entity);
        var layouts = document.RootDictionary!.GetEntry<CadDictionary>(CadDictionary.AcadLayout) ?? throw new InvalidDataException("no layouts in this drawing");
        if (!layouts.Remove(name)) throw new InvalidDataException($"sheet not found: {name}");
        if (document.BlockRecords.Remove(gone.Name) == null) throw new InvalidDataException($"sheet not removed: {gone.Name}");
        CurrentTab(document, name, next.Name);
        return new { type = "delete_layout", block, name, moved };
    }

    // The drawing remembers by its name which tab was open.
    private static void CurrentTab(CadDocument document, string before, string after)
    {
        var variables = document.RootDictionary?.GetEntry<CadDictionary>(CadDictionary.VariableDictionary);
        if (variables?.GetEntry<DictionaryVariable>("CTAB") is { } tab && string.Equals(tab.Value, before, StringComparison.OrdinalIgnoreCase)) tab.Value = after;
    }
}
