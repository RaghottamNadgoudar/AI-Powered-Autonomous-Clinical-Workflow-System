"use client";

import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { mockMedicationOrders, mockDrugInventory } from "@/services/mock-data.service";
import { cn } from "@/lib/utils";
import { Syringe, Package, AlertTriangle, ClipboardList } from "lucide-react";

export default function PharmacyPage() {
  return (
    <div className="space-y-6">
      <PageHeader title="Pharmacy" description="Medication orders, inventory management, and drug interaction alerts" />

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
        {[
          { label: "Active Orders", value: mockMedicationOrders.filter((o) => o.status === "active").length, icon: ClipboardList, color: "text-primary" },
          { label: "Flagged Interactions", value: mockMedicationOrders.filter((o) => o.interactionAlert).length, icon: AlertTriangle, color: "text-red-400" },
          { label: "Low Stock Items", value: mockDrugInventory.filter((d) => d.status === "low" || d.status === "critical").length, icon: Package, color: "text-yellow-400" },
          { label: "Total Inventory", value: mockDrugInventory.length, icon: Syringe, color: "text-emerald-400" },
        ].map((s) => (
          <Card key={s.label}><CardContent className="p-4 flex items-center gap-3"><s.icon className={`h-8 w-8 ${s.color}`} /><div><p className="text-xs text-muted-foreground">{s.label}</p><p className="text-2xl font-bold">{s.value}</p></div></CardContent></Card>
        ))}
      </div>

      <Tabs defaultValue="orders" className="space-y-4">
        <TabsList>
          <TabsTrigger value="orders">Medication Orders</TabsTrigger>
          <TabsTrigger value="inventory">Inventory</TabsTrigger>
        </TabsList>

        <TabsContent value="orders">
          <Card>
            <CardContent className="p-0">
              <Table>
                <TableHeader><TableRow>
                  <TableHead>Patient</TableHead><TableHead>Medication</TableHead><TableHead>Route</TableHead><TableHead>Frequency</TableHead><TableHead>Prescribed By</TableHead><TableHead>Status</TableHead>
                </TableRow></TableHeader>
                <TableBody>
                  {mockMedicationOrders.map((o) => (
                    <TableRow key={o.id} className={cn(o.interactionAlert && "bg-red-500/5")}>
                      <TableCell className="font-medium">{o.patient}</TableCell>
                      <TableCell>{o.medication}{o.interactionAlert && <AlertTriangle className="inline h-3.5 w-3.5 text-red-400 ml-1.5" />}</TableCell>
                      <TableCell><Badge variant="outline" className="text-[10px]">{o.route}</Badge></TableCell>
                      <TableCell className="text-sm">{o.frequency}</TableCell>
                      <TableCell className="text-sm">{o.prescribedBy}</TableCell>
                      <TableCell><Badge variant={o.status === "flagged" ? "destructive" : "secondary"} className="text-[10px]">{o.status}</Badge></TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="inventory">
          <Card>
            <CardContent className="p-0">
              <Table>
                <TableHeader><TableRow>
                  <TableHead>Medication</TableHead><TableHead>Category</TableHead><TableHead>Stock</TableHead><TableHead>Reorder Level</TableHead><TableHead>Expiry</TableHead><TableHead>Status</TableHead>
                </TableRow></TableHeader>
                <TableBody>
                  {mockDrugInventory.map((d) => (
                    <TableRow key={d.id}>
                      <TableCell className="font-medium">{d.name}</TableCell>
                      <TableCell className="text-sm">{d.category}</TableCell>
                      <TableCell className="font-mono">{d.stock} {d.unit}</TableCell>
                      <TableCell className="font-mono text-muted-foreground">{d.reorderLevel}</TableCell>
                      <TableCell className="text-sm">{d.expiryDate}</TableCell>
                      <TableCell>
                        <Badge variant="outline" className={cn("text-[10px]",
                          d.status === "critical" ? "bg-red-500/15 text-red-400" :
                          d.status === "low" ? "bg-yellow-500/15 text-yellow-400" :
                          "bg-emerald-500/15 text-emerald-400"
                        )}>{d.status}</Badge>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>
    </div>
  );
}
