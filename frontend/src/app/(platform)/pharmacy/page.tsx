"use client";

import { useState, useEffect, useCallback } from "react";
import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { cn } from "@/lib/utils";
import {
  Pill, AlertTriangle, RefreshCw, Loader2, Bot, TrendingDown, BarChart2,
  MessageSquare, Search, Filter, X, ShieldCheck, Package, FlaskConical,
} from "lucide-react";
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip,
  ResponsiveContainer, Cell,
} from "recharts";
import apiClient from "@/lib/api-client";

const CHART_COLORS = [
  "hsl(var(--chart-1))", "hsl(var(--chart-2))", "hsl(var(--chart-3))",
  "hsl(var(--chart-4))", "hsl(var(--chart-5))", "#8b5cf6",
];

const tooltipStyle = {
  background: "hsl(var(--card))",
  border: "1px solid hsl(var(--border))",
  borderRadius: "8px",
  fontSize: "12px",
};

const SEVERITY_STYLES: Record<string, string> = {
  critical: "border-red-500/50 bg-red-500/5 text-red-500",
  high: "border-orange-500/50 bg-orange-500/5 text-orange-500",
  medium: "border-yellow-500/50 bg-yellow-500/5 text-yellow-500",
  low: "border-blue-500/50 bg-blue-500/5 text-blue-500",
};

const STOCK_STATUS_STYLES: Record<string, string> = {
  ok: "bg-emerald-500/15 text-emerald-400 border-emerald-500/30",
  low: "bg-amber-500/15 text-amber-400 border-amber-500/30",
  critical: "bg-red-500/15 text-red-400 border-red-500/30",
};

const AI_QUERIES = [
  "Is Fentanyl 50mcg/mL available?",
  "Which drugs are low stock?",
  "Show all controlled substances",
  "Morphine availability in pharmacy",
  "Check antibiotic inventory",
];

interface AggregatedMedicine {
  drug_name: string;
  generic_name: string;
  category: string;
  unit: string;
  total_stock: number;
  total_reorder_level: number;
  entry_count: number;
  stock_status: "ok" | "low" | "critical";
  nearest_expiry: string | null;
  avg_price_per_unit: number;
  controlled_substance: boolean;
  requires_prescription: boolean;
  is_available: boolean;
  suppliers: string[];
}

interface PharmacyStats {
  total_unique: number;
  total_stock: number;
  low_stock_count: number;
  critical_stock_count: number;
  controlled_count: number;
  categories: string[];
}

interface PharmacyAlert {
  severity: string;
  title: string;
  description: string;
}

interface PharmacyResponse {
  medicines: AggregatedMedicine[];
  stats: PharmacyStats;
  charts: { drug_categories: { category: string; count: number }[] };
  alerts: PharmacyAlert[];
  timestamp: string;
}

export default function PharmacyPage() {
  const [data, setData] = useState<PharmacyResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Search & filter state
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [showFilters, setShowFilters] = useState(false);

  // Debounced search (400ms, matching patient search pattern)
  useEffect(() => {
    const t = setTimeout(() => setSearch(searchInput), 400);
    return () => clearTimeout(t);
  }, [searchInput]);

  const fetchData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params: Record<string, string> = {};
      if (search) params.search = search;
      if (categoryFilter) params.category = categoryFilter;
      const { data: resp } = await apiClient.get<PharmacyResponse>("/pharmacy/inventory", { params });
      setData(resp);
    } catch (e: any) {
      setError(e?.response?.data?.detail || e?.message || "Failed to load pharmacy data");
    } finally {
      setLoading(false);
    }
  }, [search, categoryFilter]);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  const hasFilters = search || categoryFilter;

  const clearFilters = () => {
    setSearchInput("");
    setSearch("");
    setCategoryFilter("");
  };

  const stats = data?.stats;
  const medicines = data?.medicines || [];
  const drugCategories = data?.charts?.drug_categories || [];
  const alerts = data?.alerts || [];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Pharmacy"
        description="Live inventory, search medicines, low-stock alerts, and drug analytics"
      >
        <Button variant="outline" size="sm" className="gap-2" onClick={fetchData} disabled={loading}>
          {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
          Refresh
        </Button>
      </PageHeader>

      {/* Loading state */}
      {loading && !data ? (
        <div className="flex items-center justify-center py-20">
          <Loader2 className="h-8 w-8 animate-spin text-primary" />
          <span className="ml-3 text-muted-foreground text-sm">Loading pharmacy data...</span>
        </div>
      ) : error ? (
        <Card className="border-red-500/30 bg-red-500/5">
          <CardContent className="p-4 text-sm text-red-500 flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            {error}
          </CardContent>
        </Card>
      ) : (
        <>
          {/* Stats Row */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            <Card>
              <CardContent className="p-4 flex items-center gap-3">
                <div className="h-10 w-10 rounded-lg bg-primary/10 flex items-center justify-center">
                  <Pill className="h-5 w-5 text-primary" />
                </div>
                <div>
                  <p className="text-2xl font-bold">{stats?.total_unique ?? 0}</p>
                  <p className="text-[11px] text-muted-foreground">Unique Medicines</p>
                </div>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="p-4 flex items-center gap-3">
                <div className="h-10 w-10 rounded-lg bg-emerald-500/10 flex items-center justify-center">
                  <Package className="h-5 w-5 text-emerald-500" />
                </div>
                <div>
                  <p className="text-2xl font-bold">{stats?.total_stock?.toLocaleString() ?? 0}</p>
                  <p className="text-[11px] text-muted-foreground">Total Stock Units</p>
                </div>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="p-4 flex items-center gap-3">
                <div className="h-10 w-10 rounded-lg bg-amber-500/10 flex items-center justify-center">
                  <AlertTriangle className="h-5 w-5 text-amber-500" />
                </div>
                <div>
                  <p className={cn("text-2xl font-bold", (stats?.low_stock_count ?? 0) > 0 ? "text-amber-500" : "")}>
                    {stats?.low_stock_count ?? 0}
                  </p>
                  <p className="text-[11px] text-muted-foreground">Low Stock Alerts</p>
                </div>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="p-4 flex items-center gap-3">
                <div className="h-10 w-10 rounded-lg bg-violet-500/10 flex items-center justify-center">
                  <ShieldCheck className="h-5 w-5 text-violet-500" />
                </div>
                <div>
                  <p className="text-2xl font-bold">{stats?.controlled_count ?? 0}</p>
                  <p className="text-[11px] text-muted-foreground">Controlled Substances</p>
                </div>
              </CardContent>
            </Card>
          </div>

          {/* Medicine Inventory Table */}
          <Card>
            <CardHeader className="pb-3">
              <div className="flex flex-col gap-3">
                <div className="flex flex-col sm:flex-row items-start sm:items-center gap-3">
                  <CardTitle className="text-base">
                    Medicine Inventory
                    {hasFilters && (
                      <Badge variant="outline" className="ml-2 text-[10px]">{medicines.length} results</Badge>
                    )}
                  </CardTitle>
                  <div className="flex items-center gap-2 ml-auto w-full sm:w-auto">
                    <div className="relative flex-1 sm:w-72">
                      <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
                      <Input
                        placeholder="Search by drug name, generic name..."
                        className="pl-9"
                        value={searchInput}
                        onChange={(e) => setSearchInput(e.target.value)}
                      />
                    </div>
                    <Button
                      variant={showFilters ? "default" : "outline"}
                      size="icon"
                      onClick={() => setShowFilters(!showFilters)}
                    >
                      <Filter className="h-4 w-4" />
                    </Button>
                    {hasFilters && (
                      <Button variant="ghost" size="sm" className="text-xs gap-1" onClick={clearFilters}>
                        <X className="h-3 w-3" />Clear
                      </Button>
                    )}
                  </div>
                </div>

                {/* Filter Row */}
                {showFilters && (
                  <div className="flex flex-wrap gap-3 p-3 bg-muted/40 rounded-lg border border-border/50">
                    <div className="space-y-1">
                      <label className="text-[10px] text-muted-foreground font-medium uppercase tracking-wider">Category</label>
                      <select
                        value={categoryFilter}
                        onChange={(e) => setCategoryFilter(e.target.value)}
                        className="h-9 px-3 rounded-md border border-border bg-background text-sm min-w-[180px]"
                      >
                        <option value="">All Categories</option>
                        {(stats?.categories || []).map((c) => (
                          <option key={c} value={c}>{c.charAt(0).toUpperCase() + c.slice(1)}</option>
                        ))}
                      </select>
                    </div>
                  </div>
                )}
              </div>
            </CardHeader>
            <CardContent className="p-0">
              {loading ? (
                <div className="flex items-center justify-center py-16">
                  <RefreshCw className="h-5 w-5 animate-spin text-muted-foreground mr-2" />
                  <span className="text-sm text-muted-foreground">Loading medicines from database...</span>
                </div>
              ) : medicines.length === 0 ? (
                <div className="flex flex-col items-center justify-center py-16 text-center gap-2">
                  <FlaskConical className="h-10 w-10 text-muted-foreground/30" />
                  <p className="text-sm text-muted-foreground">No medicines found</p>
                  {hasFilters && (
                    <Button variant="link" size="sm" onClick={clearFilters}>Clear filters</Button>
                  )}
                </div>
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Drug Name</TableHead>
                      <TableHead className="hidden md:table-cell">Generic Name</TableHead>
                      <TableHead className="hidden lg:table-cell">Category</TableHead>
                      <TableHead className="text-right">Total Stock</TableHead>
                      <TableHead className="hidden sm:table-cell">Unit</TableHead>
                      <TableHead className="text-center">Entries</TableHead>
                      <TableHead className="text-center">Status</TableHead>
                      <TableHead className="text-center hidden md:table-cell">Controlled</TableHead>
                      <TableHead className="text-right hidden lg:table-cell">Avg Price</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {medicines.map((m) => (
                      <TableRow key={m.drug_name} className="hover:bg-accent/40 transition-colors">
                        <TableCell>
                          <p className="font-medium">{m.drug_name}</p>
                          {m.nearest_expiry && (
                            <p className="text-[10px] text-muted-foreground">
                              Exp: {new Date(m.nearest_expiry).toLocaleDateString()}
                            </p>
                          )}
                        </TableCell>
                        <TableCell className="hidden md:table-cell text-sm text-muted-foreground">
                          {m.generic_name || "—"}
                        </TableCell>
                        <TableCell className="hidden lg:table-cell">
                          <Badge variant="outline" className="text-[10px]">
                            {m.category || "—"}
                          </Badge>
                        </TableCell>
                        <TableCell className="text-right font-mono font-semibold">
                          {m.total_stock.toLocaleString()}
                        </TableCell>
                        <TableCell className="hidden sm:table-cell text-sm text-muted-foreground">
                          {m.unit}
                        </TableCell>
                        <TableCell className="text-center">
                          <Badge variant="outline" className="text-[10px] bg-blue-500/10 text-blue-400 border-blue-500/30">
                            {m.entry_count}
                          </Badge>
                        </TableCell>
                        <TableCell className="text-center">
                          <Badge variant="outline" className={cn("text-[10px]", STOCK_STATUS_STYLES[m.stock_status])}>
                            {m.stock_status === "ok" ? "In Stock" : m.stock_status === "low" ? "Low" : "Critical"}
                          </Badge>
                        </TableCell>
                        <TableCell className="text-center hidden md:table-cell">
                          {m.controlled_substance ? (
                            <Badge variant="outline" className="text-[10px] bg-violet-500/10 text-violet-400 border-violet-500/30">
                              Yes
                            </Badge>
                          ) : (
                            <span className="text-xs text-muted-foreground">No</span>
                          )}
                        </TableCell>
                        <TableCell className="text-right hidden lg:table-cell font-mono text-sm">
                          ${m.avg_price_per_unit.toFixed(2)}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </CardContent>
          </Card>

          {/* Drug Category Chart */}
          {drugCategories.length > 0 && (
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-base flex items-center gap-2">
                  <BarChart2 className="h-4 w-4 text-chart-1" />
                  Drug Categories (Live Inventory)
                </CardTitle>
              </CardHeader>
              <CardContent>
                <ResponsiveContainer width="100%" height={280}>
                  <BarChart data={drugCategories}>
                    <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
                    <XAxis dataKey="category" tick={{ fontSize: 11 }} stroke="hsl(var(--muted-foreground))" />
                    <YAxis tick={{ fontSize: 12 }} stroke="hsl(var(--muted-foreground))" />
                    <Tooltip contentStyle={tooltipStyle} />
                    <Bar dataKey="count" radius={[6, 6, 0, 0]} name="Items">
                      {drugCategories.map((_: any, i: number) => (
                        <Cell key={i} fill={CHART_COLORS[i % CHART_COLORS.length]} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </CardContent>
            </Card>
          )}

          {/* Low Stock Alerts */}
          {alerts.length > 0 && (
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-base flex items-center gap-2">
                  <TrendingDown className="h-4 w-4 text-amber-500" />
                  Inventory Alerts
                  <Badge variant="outline" className="text-[10px] ml-1">{alerts.length}</Badge>
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-2">
                {alerts.map((alert, i) => (
                  <div key={i} className={`p-3 rounded-lg border flex items-start gap-2 ${SEVERITY_STYLES[alert.severity] || SEVERITY_STYLES.low}`}>
                    <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
                    <div>
                      <p className="text-sm font-medium">{alert.title}</p>
                      <p className="text-xs opacity-80 mt-0.5">{alert.description}</p>
                    </div>
                  </div>
                ))}
              </CardContent>
            </Card>
          )}
        </>
      )}

      {/* AI Query Panel */}
      <Card className="border-primary/20 bg-gradient-to-br from-primary/5 to-transparent">
        <CardHeader className="pb-2">
          <CardTitle className="text-base flex items-center gap-2">
            <Bot className="h-4 w-4 text-primary" />
            Ask Clinical AI
            <Badge variant="outline" className="text-[10px] bg-primary/10 text-primary border-primary/30 ml-1">Live</Badge>
          </CardTitle>
          <p className="text-xs text-muted-foreground">
            Query pharmacy inventory, drug availability, and order status in natural language
          </p>
        </CardHeader>
        <CardContent>
          <div className="flex flex-wrap gap-2">
            {AI_QUERIES.map((q) => (
              <button
                key={q}
                onClick={() => {
                  const event = new CustomEvent("open-chat-with-query", { detail: q });
                  window.dispatchEvent(event);
                }}
                className="flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-full border border-primary/20 bg-primary/5 hover:bg-primary/15 text-primary transition-colors cursor-pointer"
              >
                <MessageSquare className="h-3 w-3" />
                {q}
              </button>
            ))}
          </div>
        </CardContent>
      </Card>

      {data && (
        <p className="text-[10px] text-muted-foreground text-center">
          Live data · Last refreshed {new Date(data.timestamp).toLocaleTimeString()}
        </p>
      )}
    </div>
  );
}
