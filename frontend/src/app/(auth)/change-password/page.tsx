"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import {
  Card, CardContent, CardDescription, CardHeader, CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Button } from "@/components/ui/button";
import { authService } from "@/services/auth.service";
import { useAuthStore } from "@/store/auth-store";
import { PasswordStrengthMeter, isPasswordStrong } from "@/components/ui/password-strength-meter";
import { HeartPulse, Loader2, ShieldAlert, Eye, EyeOff } from "lucide-react";

export default function ChangePasswordPage() {
  const router = useRouter();
  const { user, login, token } = useAuthStore();

  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [showCurrent, setShowCurrent] = useState(false);
  const [showNext, setShowNext] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const confirmMismatch = confirm.length > 0 && next !== confirm;
  const canSubmit =
    current.length > 0 &&
    isPasswordStrong(next) &&
    next === confirm &&
    !loading;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canSubmit) return;
    setError("");
    setLoading(true);

    try {
      await authService.changePassword({ current_password: current, new_password: next }, token || "");
      // Update the local user record so must_change_password is cleared
      if (user && token) {
        login({ ...user, must_change_password: false }, token);
      }
      router.push("/dashboard");
    } catch (err: unknown) {
      const axiosErr = err as {
        response?: { data?: { detail?: string | { message?: string; unmet_rules?: string[] } } };
      };
      let errorMsg = "Failed to change password. Please try again.";
      const detail = axiosErr?.response?.data?.detail;
      
      if (Array.isArray(detail)) {
        errorMsg = detail.map(d => d.msg || "Validation error").join(", ");
      } else if (typeof detail === "object" && detail !== null) {
        if ("message" in detail && typeof detail.message === "string") {
          errorMsg = detail.message + (detail.unmet_rules ? ": " + detail.unmet_rules.join(", ") : "");
        } else {
          errorMsg = JSON.stringify(detail);
        }
      } else if (typeof detail === "string") {
        errorMsg = detail;
      }
      
      setError(errorMsg);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-background p-4">
      <div className="w-full max-w-md animate-fade-in-up">
        <Card className="glass-card shadow-2xl border-border/50">
          <CardHeader className="text-center space-y-3 pb-2">
            <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-amber-500/10 ring-1 ring-amber-500/30">
              <ShieldAlert className="h-7 w-7 text-amber-500" />
            </div>
            <div className="flex items-center justify-center gap-2 text-xs text-muted-foreground">
              <HeartPulse className="h-3.5 w-3.5 text-primary" />
              Agentic Clinical OS
            </div>
            <CardTitle className="text-xl font-bold tracking-tight">
              Set Your New Password
            </CardTitle>
            <CardDescription className="text-muted-foreground text-sm">
              Your account was created by HR. You must set a new personal password before continuing.
            </CardDescription>
          </CardHeader>

          <CardContent className="space-y-5 pt-2">
            <form onSubmit={handleSubmit} className="space-y-4">
              {/* Current (temporary) password */}
              <div className="space-y-2">
                <Label htmlFor="current-pw">Temporary Password</Label>
                <div className="relative">
                  <Input
                    id="current-pw"
                    type={showCurrent ? "text" : "password"}
                    placeholder="Enter the password sent by HR"
                    value={current}
                    onChange={(e) => setCurrent(e.target.value)}
                    required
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
                <Label htmlFor="new-pw">New Password</Label>
                <div className="relative">
                  <Input
                    id="new-pw"
                    type={showNext ? "text" : "password"}
                    placeholder="Choose a strong password"
                    value={next}
                    onChange={(e) => setNext(e.target.value)}
                    required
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
                <Label htmlFor="confirm-pw">Confirm New Password</Label>
                <div className="relative">
                  <Input
                    id="confirm-pw"
                    type={showConfirm ? "text" : "password"}
                    placeholder="Repeat your new password"
                    value={confirm}
                    onChange={(e) => setConfirm(e.target.value)}
                    required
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

              {/* Server error */}
              {error && (
                <p className="text-sm text-destructive bg-destructive/10 rounded-lg px-3 py-2">
                  {error}
                </p>
              )}

              <Button
                type="submit"
                className="w-full gap-2"
                disabled={!canSubmit}
              >
                {loading ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <ShieldAlert className="h-4 w-4" />
                )}
                Set New Password & Continue
              </Button>
            </form>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
