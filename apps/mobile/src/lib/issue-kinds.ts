// The kinds of problem and how bad it is, in both languages: the form's and the correction's (WEB-98).

export const ISSUE_TYPES: { id: string; en: string; ml: string }[] = [
  { id: 'MATERIAL_SHORTAGE', en: 'Material short', ml: 'സാധനം കുറവ്' },
  { id: 'LABOUR_SHORTAGE', en: 'Labour short', ml: 'പണിക്കാർ കുറവ്' },
  { id: 'EQUIPMENT_BREAKDOWN', en: 'Machine broke', ml: 'മെഷീൻ കേടായി' },
  { id: 'WEATHER', en: 'Weather', ml: 'കാലാവസ്ഥ' },
  { id: 'DRAWING_PENDING', en: 'Drawing pending', ml: 'ഡ്രോയിംഗ് കിട്ടിയില്ല' },
  { id: 'INSPECTION_WAITING', en: 'Waiting for inspection', ml: 'പരിശോധന കാത്ത്' },
  { id: 'QUALITY', en: 'Quality', ml: 'ഗുണനിലവാരം' },
  { id: 'SAFETY', en: 'Safety', ml: 'സുരക്ഷ' },
  { id: 'ACCESS', en: 'Access', ml: 'വഴി' },
  { id: 'OTHER', en: 'Other', ml: 'മറ്റുള്ളവ' },
]
export const SEVERITIES: { id: string; en: string; ml: string }[] = [
  { id: 'LOW', en: 'Low', ml: 'കുറവ്' },
  { id: 'MEDIUM', en: 'Medium', ml: 'ഇടത്തരം' },
  { id: 'HIGH', en: 'High', ml: 'കൂടുതൽ' },
  { id: 'CRITICAL', en: 'Work stopped', ml: 'പണി നിന്നു' },
]
