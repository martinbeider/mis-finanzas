// Configuración pública de la conexión con Supabase (no es secreta: la seguridad la dan las reglas RLS).
// Supabase → Project Settings → API: Project URL y la clave Publishable (antes "anon public").
window.MF_CONFIG = window.MF_CONFIG || {
  supabaseUrl: 'https://tcxpsdrfvxbcxmnjdmvf.supabase.co',
  supabaseAnonKey: 'sb_publishable_HmQARRHcIYU7duR2smZoaA_I9vQ0XB1'
};
