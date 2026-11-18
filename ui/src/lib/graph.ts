// タスクの図の並べ方：依存先より右に置く（列 = 依存の深さ）。同じ列の中は、渡された順に上から並べる。

export type GraphNode = { id: string; deps: string[] };
export type Placed = { id: string; col: number; row: number };

export function layout(nodes: GraphNode[]): Placed[] {
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const depth = new Map<string, number>();
  const visit = (id: string, seen: Set<string>): number => {
    const known = depth.get(id);
    if (known !== undefined) return known;
    if (seen.has(id)) return 0; // 循環は計画の検査で止まるが、画面は止めない
    seen.add(id);
    const deps = (byId.get(id)?.deps ?? []).filter((d) => byId.has(d));
    const d = deps.length === 0 ? 0 : Math.max(...deps.map((x) => visit(x, seen))) + 1;
    depth.set(id, d);
    return d;
  };
  const rows = new Map<number, number>();
  return nodes.map((n) => {
    const col = visit(n.id, new Set());
    const row = rows.get(col) ?? 0;
    rows.set(col, row + 1);
    return { id: n.id, col, row };
  });
}
