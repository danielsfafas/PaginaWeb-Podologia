from pathlib import Path

p = Path(__file__).parent / "src/components/clinical/IntakeWizard.jsx"
text = p.read_text(encoding="utf-8")
start = text.index("    if (stepId === 'consent') {")
end = text.index("    return null;", start)
new_block = """    if (stepId === 'consent') {
      return (
        <div className="space-y-4">
          <p className="text-sm leading-relaxed whitespace-pre-wrap border rounded-lg p-4 bg-muted/30 max-h-48 overflow-y-auto">
            {CONSENT_LEGAL_TEXT}
          </p>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <motion.div className="md:col-span-2 rounded-xl border bg-muted/20 p-4 space-y-3">
              <div>
                <Label className="text-muted-foreground">Nombre del paciente (paso 1)</Label>
                <p className="mt-1 text-lg font-semibold">
                  {(intake.personal?.full_name || '').trim() || '— Complete el paso 1'}
                </p>
              </div>
              <div>
                <Label htmlFor="consent-signed-at">Fecha del consentimiento</Label>
                <Input
                  id="consent-signed-at"
                  type="date"
                  className="mt-1 h-11 max-w-xs"
                  value={consent.signed_at || todayYmdInClinic()}
                  onChange={(e) => setConsent({ ...consent, signed_at: e.target.value })}
                />
              </div>
            </div>
            <div className="md:col-span-2 rounded-xl border border-dashed p-4 space-y-2">
              <p className="text-sm font-medium text-muted-foreground">
                Datos del podólogo (Settings → Historia clínica)
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-sm">
                <div>
                  <span className="text-muted-foreground">Podólogo(a):</span>
                  <p className="font-medium">{consentDefaults.name || '— Sin configurar'}</p>
                </div>
                <div>
                  <span className="text-muted-foreground">Cédula profesional:</span>
                  <p className="font-medium">{consentDefaults.license || '— Sin configurar'}</p>
                </div>
              </div>
            </div>
          </div>
          <label className="flex items-start gap-3 cursor-pointer rounded-lg border p-4 bg-sage-50">
            <Checkbox
              checked={!!consent.authorized}
              onCheckedChange={(c) => setConsent({ ...consent, authorized: Boolean(c) })}
            />
            <span className="text-sm">He leído la información y autorizo la práctica podológica descrita.</span>
          </label>
        </div>
      );
    }

"""
new_block = new_block.replace("motion.div className=\"md:col-span-2 rounded-xl", "div className=\"md:col-span-2 rounded-xl", 1)
p.write_text(text[:start] + new_block + text[end:], encoding="utf-8")
print("patched")
