p = "tools/shell.py"
src = open(p, encoding="utf-8").read()

# Найти место после добавления f_meta в st_subnb
old = '''        self.st_meta_tv.pack(fill="both", expand=True)
        self.st_subnb.add(f_meta, text="Мета (закономерности)")

        right = tk.Frame(mid, bg=BG); right.pack(side="right", fill="y", padx=(6, 0))'''

new = '''        self.st_meta_tv.pack(fill="both", expand=True)
        self.st_subnb.add(f_meta, text="Мета (закономерности)")

        # Вкладка Арбитраж
        f_arb = ttk.Frame(self.st_subnb)
        arb_cols = ("ts", "pair", "spread", "ema", "dev", "signal", "max_day", "min_day")
        self.st_arb_tv = ttk.Treeview(f_arb, columns=arb_cols, show="headings")
        for c, ttl, w in [("ts", "Время", 130), ("pair", "Связка", 100), ("spread", "Спред", 90),
                          ("ema", "EMA", 90), ("dev", "Откл.", 90), ("signal", "Сигнал", 80),
                          ("max_day", "Макс.день", 100), ("min_day", "Мин.день", 100)]:
            self.st_arb_tv.heading(c, text=ttl)
            self.st_arb_tv.column(c, width=w, anchor="center")
        self.st_arb_tv.pack(fill="both", expand=True)
        self.st_subnb.add(f_arb, text="Арбитраж")

        # Вкладка Фандинг
        f_fund = ttk.Frame(self.st_subnb)
        fund_cols = ("ts", "sym", "settled", "fpc", "position", "total")
        self.st_fund_tv = ttk.Treeview(f_fund, columns=fund_cols, show="headings")
        for c, ttl, w in [("ts", "Время", 130), ("sym", "Тикер", 80), ("settled", "Ставка", 100),
                          ("fpc", "За контракт", 110), ("position", "Позиция", 80), ("total", "Итого", 110)]:
            self.st_fund_tv.heading(c, text=ttl)
            self.st_fund_tv.column(c, width=w, anchor="center")
        self.st_fund_tv.pack(fill="both", expand=True)
        self.st_subnb.add(f_fund, text="Фандинг")

        right = tk.Frame(mid, bg=BG); right.pack(side="right", fill="y", padx=(6, 0))'''

src = src.replace(old, new)
open(p, "w", encoding="utf-8").write(src)
print("OK: stats tabs added")