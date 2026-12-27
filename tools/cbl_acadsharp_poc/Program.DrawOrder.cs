using System.Globalization;
using System.Text.Json;
using ACadSharp;
using ACadSharp.Entities;
using ACadSharp.Objects;
using ACadSharp.Tables;

namespace CblAcadSharpPoc;

// Which object lies over which.  AutoCAD draws the objects of a block in the order of their
// handles; the SORTENTS table of the block gives some of them another handle to be sorted by.
internal static partial class Program
{
    // "moves", one after the other: "front" and "back" put objects over or under all others,
    // "over" right over the highest of some others (at the back without any), "own" back to
    // the place they had when the drawing was opened ("key", or their own handle).
    private static object SetDrawOrder(CadDocument document, JsonElement op, Dictionary<string, Entity> made)
    {
        var space = SpaceOf(document, op);
        var table = space.SortEntitiesTable;
        var keys = new Dictionary<ulong, ulong>();
        if (table != null)
            foreach (var sorter in table)
                if (sorter.Entity != null && ReferenceEquals(sorter.Entity.Owner, space)) keys[sorter.Entity.Handle] = sorter.SortHandle;
        ulong At(Entity entity) => keys.TryGetValue(entity.Handle, out var key) ? key : entity.Handle;

        var byHandle = space.Entities.ToDictionary(x => x.Handle);
        int missing = 0;
        List<Entity> Find(JsonElement move, string name)
        {
            var list = new List<Entity>();
            if (!move.TryGetProperty(name, out var ids) || ids.ValueKind != JsonValueKind.Array) return list;
            foreach (var id in ids.EnumerateArray())
            {
                var text = id.GetString() ?? string.Empty;
                Entity? entity = null;
                if (text.StartsWith('#')) made.TryGetValue(text[1..], out entity);
                else if (ulong.TryParse(text, NumberStyles.HexNumber, CultureInfo.InvariantCulture, out var handle)) byHandle.TryGetValue(handle, out entity);
                if (entity != null && ReferenceEquals(entity.Owner, space)) list.Add(entity); else missing++;
            }
            return list;
        }

        if (!op.TryGetProperty("moves", out var moves) || moves.ValueKind != JsonValueKind.Array) throw new InvalidDataException("draw_order requires moves");
        foreach (var move in moves.EnumerateArray().Where(x => RequiredString(x, "to") == "own"))
        {
            var own = move.TryGetProperty("key", out var value) && ulong.TryParse(value.GetString(), NumberStyles.HexNumber, CultureInfo.InvariantCulture, out var key) ? key : (ulong?)null;
            foreach (var entity in Find(move, "ids"))
                if (own is { } at) keys[entity.Handle] = at; else keys.Remove(entity.Handle);
        }

        var order = space.Entities.OrderBy(At).ThenBy(x => x.Handle).ToList();
        var moved = new HashSet<ulong>();
        foreach (var move in moves.EnumerateArray())
        {
            var to = RequiredString(move, "to");
            if (to == "own") continue;
            var list = Find(move, "ids");
            if (list.Count == 0) continue;
            var set = list.Select(x => x.Handle).ToHashSet();
            order.RemoveAll(x => set.Contains(x.Handle));
            int place = to switch
            {
                "front" => order.Count,
                "back" => 0,
                "over" => Find(move, "over").Select(x => order.IndexOf(x) + 1).DefaultIfEmpty(0).Max(),
                _ => throw new InvalidDataException($"unknown draw order: {to}"),
            };
            order.InsertRange(place, list);
            moved.UnionWith(set);
        }

        if (moved.Count > 0 && !KeysForMoved(space, order, moved, keys))
        {
            // No room between two neighbours: the handles of the objects are dealt out anew.
            var handles = order.Select(x => x.Handle).OrderBy(x => x).ToArray();
            for (int i = 0; i < order.Count; i++) keys[order[i].Handle] = handles[i];
        }

        var entries = order.Where(x => At(x) != x.Handle).ToList();
        if (table != null || entries.Count > 0)
        {
            table ??= space.CreateSortEntitiesTable();
            table.Clear();
            foreach (var entity in entries) table.Add(entity, At(entity));
        }
        return new { type = "draw_order", moved = moved.Count, entries = entries.Count, missing };
    }

    // The others keep what they are sorted by; each run of moved objects takes values
    // between its neighbours.  False when there are too few.
    private static bool KeysForMoved(BlockRecord space, List<Entity> order, HashSet<ulong> moved, Dictionary<ulong, ulong> keys)
    {
        ulong At(Entity entity) => keys.TryGetValue(entity.Handle, out var key) ? key : entity.Handle;
        for (int i = 0; i < order.Count;)
        {
            if (!moved.Contains(order[i].Handle)) { i++; continue; }
            int end = i;
            while (end < order.Count && moved.Contains(order[end].Handle)) end++;
            ulong low = i == 0 ? 0 : At(order[i - 1]);
            if (end == order.Count)
            {
                // On top: handles no other object has or will get.
                foreach (var entity in order.GetRange(i, end - i))
                {
                    var key = Math.Max(UnusedHandle(space), low + 1);
                    keys[entity.Handle] = low = key;
                }
            }
            else
            {
                ulong high = At(order[end]), count = (ulong)(end - i);
                if (high <= low || high - low - 1 < count) return false;
                // Near the neighbour they lie next to, with some room between them.
                ulong step = Math.Clamp((high - low) / (count + 1), 1, 16);
                for (int k = i; k < end; k++) keys[order[k].Handle] = i == 0 ? high - step * (ulong)(end - k) : low + step * (ulong)(k - i + 1);
            }
            i = end;
        }
        return true;
    }

    private static ulong UnusedHandle(BlockRecord space)
    {
        var point = new Point();
        space.Entities.Add(point);
        var handle = point.Handle;
        space.Entities.Remove(point);
        return handle;
    }

    // The tables do not name objects that were deleted.
    private static void ForgetRemovedInDrawOrder(CadDocument document)
    {
        foreach (var space in document.BlockRecords)
        {
            var table = space.SortEntitiesTable;
            if (table == null || table.All(x => x.Entity != null && ReferenceEquals(x.Entity.Owner, space))) continue;
            var kept = table.Where(x => x.Entity != null && ReferenceEquals(x.Entity.Owner, space)).Select(x => (x.Entity, x.SortHandle)).ToList();
            table.Clear();
            foreach (var (entity, key) in kept) table.Add(entity, key);
        }
    }
}
