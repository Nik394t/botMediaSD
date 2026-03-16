import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'core/app_config.dart';
import 'core/api_client.dart';
import 'core/theme/app_theme.dart';
import 'features/auth/login_page.dart';
import 'features/shell/app_shell.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();

  const backendUrlEnv = String.fromEnvironment('BACKEND_URL',
      defaultValue: 'http://localhost:8080');
  const backendApiKeyEnv =
      String.fromEnvironment('BACKEND_API_KEY', defaultValue: '');
  const actingUserIdEnv =
      int.fromEnvironment('ACTING_USER_ID', defaultValue: 0);

  final prefs = await SharedPreferences.getInstance();
  final backendUrl =
      normalizeBaseUrl(prefs.getString(prefBackendUrl) ?? backendUrlEnv);
  final backendApiKey = prefs.getString(prefBackendApiKey) ?? backendApiKeyEnv;
  final actingUserId = prefs.getInt(prefActingUserId) ?? actingUserIdEnv;
  final initialTheme = parseThemeVariant(prefs.getString(prefThemeVariant));
  final authToken = prefs.getString(prefAuthToken) ?? '';
  final authRole = prefs.getString(prefAuthRole) ?? '';
  final authLogin = prefs.getString(prefAuthLogin) ?? '';
  final authFullName = prefs.getString(prefAuthFullName) ?? '';

  final apiClient = ApiClient(
    baseUrl: backendUrl,
    apiKey: backendApiKey,
    actingUserId: actingUserId,
    authToken: authToken,
  );

  runApp(ApplicationBotApp(
    apiClient: apiClient,
    initialTheme: initialTheme,
    initialAuth: authToken.isNotEmpty
        ? AuthSession(
            token: authToken,
            userId: actingUserId,
            role: authRole,
            login: authLogin,
            fullName: authFullName.isNotEmpty ? authFullName : null,
          )
        : null,
  ));
}

class ApplicationBotApp extends StatefulWidget {
  const ApplicationBotApp({
    super.key,
    required this.apiClient,
    required this.initialTheme,
    required this.initialAuth,
  });

  final ApiClient apiClient;
  final AppThemeVariant initialTheme;
  final AuthSession? initialAuth;

  @override
  State<ApplicationBotApp> createState() => _ApplicationBotAppState();
}

class _ApplicationBotAppState extends State<ApplicationBotApp> {
  late AppThemeVariant _themeVariant;
  AuthSession? _authSession;

  @override
  void initState() {
    super.initState();
    _themeVariant = widget.initialTheme;
    _authSession = widget.initialAuth;
  }

  Future<void> _setTheme(AppThemeVariant value) async {
    if (value == _themeVariant) {
      return;
    }
    setState(() {
      _themeVariant = value;
    });
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(prefThemeVariant, themeVariantKey(value));
  }

  Future<void> _handleLoggedIn(AuthLoginResult result) async {
    final session = AuthSession(
      token: result.token,
      userId: result.user.userId,
      role: result.user.role,
      login: result.user.login,
      fullName: result.user.fullName,
    );
    setState(() {
      _authSession = session;
    });
    widget.apiClient.updateConfig(
      actingUserId: result.user.userId,
      authToken: result.token,
    );

    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(prefAuthToken, session.token);
    await prefs.setInt(prefActingUserId, session.userId);
    await prefs.setString(prefAuthRole, session.role);
    await prefs.setString(prefAuthLogin, session.login);
    await prefs.setString(prefAuthFullName, session.fullName ?? '');
  }

  Future<void> _logout() async {
    try {
      await widget.apiClient.logout();
    } catch (_) {
      // Local logout should still proceed if server is unavailable.
    }
    widget.apiClient.updateConfig(authToken: '');
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove(prefAuthToken);
    await prefs.remove(prefAuthRole);
    await prefs.remove(prefAuthLogin);
    await prefs.remove(prefAuthFullName);
    await prefs.remove(prefActingUserId);
    setState(() {
      _authSession = null;
    });
  }

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'ServeOne',
      theme: AppTheme.build(_themeVariant),
      locale: const Locale('ru', 'RU'),
      supportedLocales: const [
        Locale('ru', 'RU'),
      ],
      localizationsDelegates: const [
        GlobalMaterialLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
        GlobalCupertinoLocalizations.delegate,
      ],
      home: _authSession == null
          ? LoginPage(
              apiClient: widget.apiClient,
              onLoggedIn: _handleLoggedIn,
            )
          : AppShell(
              apiClient: widget.apiClient,
              themeVariant: _themeVariant,
              onThemeChanged: _setTheme,
              currentUserLogin: _authSession!.login,
              currentUserRole: _authSession!.role,
              currentUserFullName: _authSession!.fullName,
              onLogout: _logout,
            ),
    );
  }
}

class AuthSession {
  const AuthSession({
    required this.token,
    required this.userId,
    required this.role,
    required this.login,
    this.fullName,
  });

  final String token;
  final int userId;
  final String role;
  final String login;
  final String? fullName;
}
