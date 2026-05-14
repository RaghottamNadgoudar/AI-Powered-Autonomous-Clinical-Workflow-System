"use client";

import { useState } from "react";
import { useAuthStore } from "@/store/auth-store";
import { ROLE_LABELS, DEPARTMENT_LABELS } from "@/lib/constants";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Separator } from "@/components/ui/separator";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Button } from "@/components/ui/button";
import { PasswordStrengthMeter, isPasswordStrong } from "@/components/ui/password-strength-meter";
import { authService } from "@/services/auth.service";
import {
  User, Mail, Briefcase, Building2, BadgeCheck,
  ShieldCheck, Clock, Hash, KeyRound, Loader2, CheckCircle2,
  AlertTriangle, Eye, EyeOff,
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
  const { user, login, token } = useAuthStore();

  // Change-password form state
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [showCurrent, setShowCurrent] = useState(false);
  const [showNext, setShowNext] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [pwError, setPwError] = useState("");
  const [pwSuccess, setPwSuccess] = useState("");
  const [pwLoading, setPwLoading] = useState(false);

  if (!user) return null;

  const initials = user.full_name
    ?.split(" ")
    .map((w) => w[0])
    .join("")
    .slice(0, 2)
    .toUpperCase() || "?";

  const roleLabel = user.role ? ROLE_LABELS[user.role] : "Unknown";
  const deptLabel = user.department ? DEPARTMENT_LABELS[user.department] : "Unknown";

  const confirmMismatch = confirm.length > 0 && next !== confirm;
  const canSubmit =
    current.length > 0 && isPasswordStrong(next) && next === confirm && !pwLoading;

  const handleChangePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canSubmit) return;
    setPwError("");
    setPwSuccess("");
    setPwLoading(true);

    try {
      await authService.changePassword(current, next);
      // Clear must_change_password flag in local store
      if (user && token) {
        login({ ...user, must_change_password: false }, token);
      }
      setPwSuccess("Password changed successfully!");
      setCurrent("");
      setNext("");
      setConfirm("");
    } catch (err: unknown) {
      const axiosErr = err as {
        response?: { data?: { detail?: string | { message?: string; unmet_rules?: string[] } } };
      };
      const detail = axiosErr?.response?.data?.detail;
      if (typeof detail === "object" && detail?.message) {
        setPwError(detail.message);
      } else {
        setPwError((detail as string) ?? "Failed to change password.");
      }
    } finally {
      setPwLoading(false);
    }
  };

  return (
    <div className="max-w-2xl mx-auto space-y-6">
      {/* Force-change banner */}
      {user.must_change_password && (
        <div className="flex items-start gap-3 rounded-lg border border-amber-500/40 bg-amber-500/10 px-4 py-3 text-sm text-amber-700 dark:text-amber-400">
          <AlertTriangle className="h-4 w-4 mt-0.5 shrink-0" />
          <span>
            <strong>Action required:</strong> Your account was created by HR with a temporary
            password. Please set a new personal password below before continuing.
          </span>
        </div>
      )}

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

      {/* Change password */}
      <Card className="border-border/60">
        <CardHeader className="pb-2">
          <div className="flex items-center gap-2">
            <KeyRound className="h-4 w-4 text-primary" />
            <CardTitle className="text-base">Change Password</CardTitle>
          </div>
          <CardDescription>
            Choose a strong password with at least 8 characters, uppercase, lowercase, digit, and a
            special character.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleChangePassword} className="space-y-4">
            {/* Current password */}
            <div className="space-y-2">
              <Label htmlFor="profile-current-pw">Current Password</Label>
              <div className="relative">
                <Input
                  id="profile-current-pw"
                  type={showCurrent ? "text" : "password"}
                  placeholder="Your current password"
                  value={current}
                  onChange={(e) => { setCurrent(e.target.value); setPwSuccess(""); }}
                  autoComplete="current-password"
                />
                <button
                  type="button"
                  onClick={() => setShowCurrent(!showCurrent)}
                  className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                  tabIndex={-1}
                >
                  {showCurrent ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
            </div>

            {/* New password */}
            <div className="space-y-2">
              <Label htmlFor="profile-new-pw">New Password</Label>
              <div className="relative">
                <Input
                  id="profile-new-pw"
                  type={showNext ? "text" : "password"}
                  placeholder="Choose a strong password"
                  value={next}
                  onChange={(e) => { setNext(e.target.value); setPwSuccess(""); }}
                  autoComplete="new-password"
                />
                <button
                  type="button"
                  onClick={() => setShowNext(!showNext)}
                  className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                  tabIndex={-1}
                >
                  {showNext ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
              <PasswordStrengthMeter password={next} />
            </div>

            {/* Confirm new password */}
            <div className="space-y-2">
              <Label htmlFor="profile-confirm-pw">Confirm New Password</Label>
              <div className="relative">
                <Input
                  id="profile-confirm-pw"
                  type={showConfirm ? "text" : "password"}
                  placeholder="Repeat your new password"
                  value={confirm}
                  onChange={(e) => { setConfirm(e.target.value); setPwSuccess(""); }}
                  autoComplete="new-password"
                  className={confirmMismatch ? "border-destructive focus-visible:ring-destructive" : ""}
                />
                <button
                  type="button"
                  onClick={() => setShowConfirm(!showConfirm)}
                  className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                  tabIndex={-1}
                >
                  {showConfirm ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
              {confirmMismatch && (
                <p className="text-xs text-destructive">Passwords do not match.</p>
              )}
            </div>

            {/* Feedback */}
            {pwError && (
              <p className="text-sm text-destructive bg-destructive/10 rounded-lg px-3 py-2">
                {pwError}
              </p>
            )}
            {pwSuccess && (
              <div className="flex items-center gap-2 text-sm text-emerald-600 bg-emerald-500/10 rounded-lg px-3 py-2">
                <CheckCircle2 className="h-4 w-4 shrink-0" />
                {pwSuccess}
              </div>
            )}

            <Button type="submit" className="gap-2" disabled={!canSubmit}>
              {pwLoading ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <KeyRound className="h-4 w-4" />
              )}
              Update Password
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
