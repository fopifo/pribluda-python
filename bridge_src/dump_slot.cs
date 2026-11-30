using System;
using System.Reflection;
using ICore;

class Dump {
    static void Main() {
        var t = typeof(IDispatcherSlot);
        Console.WriteLine("=== IDispatcherSlot ===");
        foreach (var m in t.GetMethods()) Console.WriteLine($"  {m.ReturnType.Name} {m.Name}({string.Join(", ", Array.ConvertAll(m.GetParameters(), p => p.ParameterType.Name + " " + p.Name))})");
        foreach (var p in t.GetProperties()) Console.WriteLine($"  prop: {p.PropertyType.Name} {p.Name}");
        foreach (var e in t.GetEvents()) Console.WriteLine($"  event: {e.EventHandlerType.Name} {e.Name}");
    }
}
