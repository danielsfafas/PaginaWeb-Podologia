import { Label } from '../ui/label';
import { Checkbox } from '../ui/checkbox';

/**
 * Opciones grandes tipo “tarjeta” (radio o varias con checkbox).
 * Pensado para personal de tercera edad.
 */
export function OptionGroup({
  label,
  value,
  onChange,
  options,
  multiple = false,
  className = '',
}) {
  if (multiple) {
    const selected = Array.isArray(value) ? value : [];
    const toggle = (optValue) => {
      const next = selected.includes(optValue)
        ? selected.filter((x) => x !== optValue)
        : [...selected, optValue];
      onChange(next);
    };
    return (
      <div className={className}>
        {label ? <Label className="text-base font-semibold mb-2 block">{label}</Label> : null}
        <div className="flex flex-wrap gap-2">
          {options.map((opt) => {
            const on = selected.includes(opt.value);
            return (
              <label
                key={opt.value}
                className={`flex items-center gap-2 rounded-xl border-2 px-4 py-3 cursor-pointer min-h-[3rem] transition-colors ${
                  on ? 'border-primary bg-primary/10 font-medium' : 'border-border bg-background hover:bg-muted/40'
                }`}
              >
                <Checkbox checked={on} onCheckedChange={() => toggle(opt.value)} />
                <span>{opt.label}</span>
              </label>
            );
          })}
        </div>
      </div>
    );
  }

  return (
    <div className={className}>
      {label ? <Label className="text-base font-semibold mb-2 block">{label}</Label> : null}
      <div className="flex flex-wrap gap-2" role="radiogroup" aria-label={label || undefined}>
        {options.map((opt) => {
          const on = value === opt.value;
          return (
            <label
              key={opt.value || '__empty'}
              className={`flex items-center justify-center rounded-xl border-2 px-4 py-3 cursor-pointer min-h-[3rem] min-w-[4.5rem] text-center transition-colors ${
                on ? 'border-primary bg-primary text-primary-foreground font-semibold shadow-sm' : 'border-border bg-background hover:bg-muted/40'
              }`}
            >
              <input
                type="radio"
                className="sr-only"
                name={label || 'option'}
                checked={on}
                onChange={() => onChange(opt.value)}
              />
              <span>{opt.label}</span>
            </label>
          );
        })}
      </div>
    </div>
  );
}

/** Fila reflexo: izquierdo / derecho con radios compactos */
export function ReflexOptionRow({ label, leftVal, rightVal, onLeft, onRight, options }) {
  const opts = (options || []).filter((o) => o.value !== '');
  const cell = (sideVal, onSide, sideLabel) => (
    <div className="space-y-1">
      <span className="text-xs font-medium text-muted-foreground">{sideLabel}</span>
      <div className="flex flex-wrap gap-1">
        {opts.map((opt) => {
          const on = sideVal === opt.value;
          return (
            <label
              key={`${sideLabel}-${opt.value}`}
              className={`rounded-lg border px-2 py-1.5 text-xs cursor-pointer ${
                on ? 'border-primary bg-primary/15 font-semibold' : 'border-border'
              }`}
            >
              <input
                type="radio"
                className="sr-only"
                checked={on}
                onChange={() => onSide(opt.value)}
              />
              {opt.label}
            </label>
          );
        })}
      </div>
    </div>
  );
  return (
    <tr className="border-b border-border/60 align-top">
      <td className="py-3 pr-2 text-sm font-medium">{label}</td>
      <td className="py-3 px-1">{cell(leftVal, onLeft, 'Izquierdo')}</td>
      <td className="py-3 pl-1">{cell(rightVal, onRight, 'Derecho')}</td>
    </tr>
  );
}
