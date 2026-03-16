const String prefBackendUrl = 'backend_url';
const String prefBackendApiKey = 'backend_api_key';
const String prefActingUserId = 'acting_user_id';
const String prefThemeVariant = 'theme_variant';
const String prefShowSectionSearch = 'show_section_search';
const String prefAuthToken = 'auth_token';
const String prefAuthRole = 'auth_role';
const String prefAuthLogin = 'auth_login';
const String prefAuthFullName = 'auth_full_name';

String normalizeBaseUrl(String value) {
  final trimmed = value.trim();
  if (trimmed.isEmpty) {
    return '';
  }
  if (trimmed.endsWith('/')) {
    return trimmed.substring(0, trimmed.length - 1);
  }
  return trimmed;
}
