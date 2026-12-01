import type { InputHTMLAttributes, ReactNode, SelectHTMLAttributes, TextareaHTMLAttributes } from "react";

const CONTROL =
  "w-full rounded-[12px] border border-line bg-bg-2 px-3.5 text-sm text-text placeholder:text-text-2/70 transition-colors hover:border-line-strong focus:border-primary focus:outline-none disabled:opacity-50";

export function Field({ label, hint, error, htmlFor, children }: {
  label: string;
  hint?: string;
  error?: string;
  htmlFor: string;
  children: ReactNode;
}) {
  return (
    <div className="space-y-1.5">
      <label htmlFor={htmlFor} className="block text-[13px] font-medium text-text-2">
        {label}
      </label>
      {children}
      {error ? (
        <p className="text-[13px] text-danger" role="alert">
          {error}
        </p>
      ) : hint ? (
        <p className="text-[12px] text-text-2/80">{hint}</p>
      ) : null}
    </div>
  );
}

export function Input(props: InputHTMLAttributes<HTMLInputElement>) {
  return <input {...props} className={`${CONTROL} h-11 ${props.className ?? ""}`} />;
}

export function Textarea(props: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea {...props} className={`${CONTROL} min-h-20 py-2 ${props.className ?? ""}`} />;
}

export function Select(props: SelectHTMLAttributes<HTMLSelectElement>) {
  return <select {...props} className={`${CONTROL} h-11 ${props.className ?? ""}`} />;
}

export function Checkbox({ id, children, ...props }: InputHTMLAttributes<HTMLInputElement> & { id: string; children: ReactNode }) {
  return (
    <label htmlFor={id} className="flex items-start gap-2.5 text-sm text-text-2">
      <input id={id} type="checkbox" {...props} className="mt-0.5 size-4 shrink-0 accent-[#E2B866]" />
      <span>{children}</span>
    </label>
  );
}
