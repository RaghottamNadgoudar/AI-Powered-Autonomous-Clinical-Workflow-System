"use client";

import { useAuthStore } from "@/store/auth-store";
import { ROLE_LABELS, DEPARTMENT_LABELS } from "@/lib/constants";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Separator } from "@/components/ui/separator";
import {
  User, Mail, Briefcase, Building2, BadgeCheck,
  ShieldCheck, Clock, Hash,
} from "lucide-react";

function ProfileField({
  icon: Icon,
  label,
  value,
}: {
  icon: React.ElementType;
  label: string;
  value: string | undefined | null;
}) {
  return (
    <div className="flex items-start gap-3 py-3">
      <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-primary/10">
        <Icon className="h-4 w-4 text-primary" />
      </div>
      <div className="flex-1 min-w-0">
        <p className="text-xs text-muted-foreground font-medium uppercase tracking-wide">{label}</p>
        <p className="text-sm font-medium mt-0.5 truncate">{value || "—"}</p>
      </div>
    </div>
  );
}

export default function ProfilePage() {
  const user = useAuthStore((s) => s.user);

  if (!user) return null;

  const initials = user.full_name
    ?.split(" ")
    .map((w) => w[0])
    .join("")
    .slice(0, 2)
    .toUpperCase() || "?";

  const roleLabel = user.role ? ROLE_LABELS[user.role] : "Unknown";
  const deptLabel = user.department ? DEPARTMENT_LABELS[user.department] : "Unknown";

  return (
    <div className="max-w-2xl mx-auto space-y-6">
      {/* Header card */}
      <Card className="border-border/60">
        <CardContent className="pt-6">
          <div className="flex items-center gap-5">
            {/* Avatar */}
            <div className="relative">
              <div className="flex h-20 w-20 items-center justify-center rounded-2xl bg-primary/10 ring-2 ring-primary/20 text-2xl font-bold text-primary select-none">
                {initials}
              </div>
              <span className="absolute -bottom-1 -right-1 flex h-5 w-5 items-center justify-center rounded-full bg-emerald-500 ring-2 ring-background">
                <span className="h-2 w-2 rounded-full bg-white" />
              </span>
            </div>

            {/* Name + role */}
            <div className="flex-1 min-w-0">
              <h2 className="text-xl font-bold tracking-tight truncate">{user.full_name}</h2>
              <p className="text-sm text-muted-foreground mt-0.5 truncate">{user.email}</p>
              <div className="flex flex-wrap gap-2 mt-2">
                <Badge variant="secondary" className="gap-1">
                  <ShieldCheck className="h-3 w-3" />
                  {roleLabel}
                </Badge>
                <Badge variant="outline" className="gap-1">
                  <Building2 className="h-3 w-3" />
                  {deptLabel}
                </Badge>
                {user.is_active && (
                  <Badge className="gap-1 bg-emerald-500/15 text-emerald-600 border-emerald-500/30 hover:bg-emerald-500/20">
                    <BadgeCheck className="h-3 w-3" />
                    Active
                  </Badge>
                )}
              </div>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Account details */}
      <Card className="border-border/60">
        <CardHeader className="pb-2">
          <CardTitle className="text-base">Account Details</CardTitle>
          <CardDescription>Your clinical identity and access credentials</CardDescription>
        </CardHeader>
        <CardContent className="divide-y divide-border/50">
          <ProfileField icon={User} label="Full Name" value={user.full_name} />
          <ProfileField icon={Mail} label="Email Address" value={user.email} />
          <ProfileField icon={Hash} label="Employee ID" value={user.employee_id || "N/A"} />
          <ProfileField icon={Briefcase} label="Role" value={roleLabel} />
          <ProfileField icon={Building2} label="Department" value={deptLabel} />
        </CardContent>
      </Card>

      {/* Access info */}
      <Card className="border-border/60">
        <CardHeader className="pb-2">
          <CardTitle className="text-base">Access Information</CardTitle>
          <CardDescription>Security and session details</CardDescription>
        </CardHeader>
        <CardContent className="divide-y divide-border/50">
          <ProfileField icon={ShieldCheck} label="Account Status" value={user.is_active ? "Active" : "Inactive"} />
          <ProfileField icon={Clock} label="Session" value="Active — expires in 60 minutes" />
        </CardContent>
      </Card>
    </div>
  );
}
