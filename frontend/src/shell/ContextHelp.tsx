interface ContextHelpProps {
  id: string;
  label: string;
  children: string;
}

export function ContextHelp({ id, label, children }: ContextHelpProps) {
  return <button className="context-help" type="button"
    aria-label={label} aria-describedby={id}>
    <span aria-hidden="true">i</span>
    <span id={id} className="context-tooltip" role="tooltip"
      aria-label={`${label} 내용`}>{children}</span>
  </button>;
}
