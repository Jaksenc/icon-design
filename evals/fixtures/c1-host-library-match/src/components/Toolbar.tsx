import { Settings, Bell } from "lucide-react";

const buttonClass = "inline-flex size-8 items-center justify-center rounded hover:bg-slate-100";

export function Toolbar() {
  return (
    <div role="toolbar" aria-label="Workspace" className="flex gap-1 text-slate-700">
      <button type="button" className={buttonClass} aria-label="Settings">
        <Settings size={16} aria-hidden="true" />
      </button>
      <button type="button" className={buttonClass} aria-label="Notifications">
        <Bell size={16} aria-hidden="true" />
      </button>
    </div>
  );
}
