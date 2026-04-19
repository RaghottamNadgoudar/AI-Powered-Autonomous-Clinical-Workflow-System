"use client";
import { useAuthStore } from "@/lib/store";
import { getRoleLabel, getRoleColor } from "@/lib/utils";

interface HeaderProps {
  title: string;
  subtitle?: string;
}

export default function Header({ title, subtitle }: HeaderProps) {
  const { user } = useAuthStore();

  return (
    <header className="h-16 bg-white border-b border-slate-200 flex items-center justify-between px-6 shrink-0">
      <div>
        <h1 className="text-base font-semibold text-slate-900">{title}</h1>
        {subtitle && <p className="text-xs text-slate-500">{subtitle}</p>}
      </div>

      <div className="flex items-center gap-4">
        {/* Live clock */}
        <LiveClock />

        {/* Role badge */}
        {user && (
          <span className={`text-xs font-medium px-2.5 py-1 rounded-full ${getRoleColor(user.role)}`}>
            {getRoleLabel(user.role)}
          </span>
        )}

        {/* Department badge */}
        {user && (
          <span className="text-xs font-medium px-2.5 py-1 rounded-full bg-slate-100 text-slate-600 uppercase tracking-wide">
            {user.department}
          </span>
        )}
      </div>
    </header>
  );
}

function LiveClock() {
  "use client";
  const [time, setTime] = require("react").useState(() => new Date().toLocaleTimeString("en-IN", { hour12: false }));
  require("react").useEffect(() => {
    const id = setInterval(() => setTime(new Date().toLocaleTimeString("en-IN", { hour12: false })), 1000);
    return () => clearInterval(id);
  }, []);
  return (
    <span className="text-xs font-mono text-slate-500 bg-slate-50 border border-slate-200 px-2.5 py-1 rounded-md">
      {time}
    </span>
  );
}
