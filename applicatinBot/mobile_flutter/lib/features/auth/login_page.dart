import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../../core/api_client.dart';
import '../../core/app_config.dart';

class LoginPage extends StatefulWidget {
  const LoginPage({
    super.key,
    required this.apiClient,
    required this.onLoggedIn,
  });

  final ApiClient apiClient;
  final Future<void> Function(AuthLoginResult result) onLoggedIn;

  @override
  State<LoginPage> createState() => _LoginPageState();
}

class _LoginPageState extends State<LoginPage> {
  final _loginController = TextEditingController();
  final _passwordController = TextEditingController();
  late final TextEditingController _serverController;
  late final TextEditingController _apiKeyController;
  final _bootstrapLoginController = TextEditingController();
  final _bootstrapPasswordController = TextEditingController();
  final _bootstrapFullNameController = TextEditingController();

  bool _busy = false;
  bool _bootstrapBusy = false;
  bool _hidePassword = true;
  bool _hideApiKey = true;
  bool _hideBootstrapPassword = true;
  String? _error;
  String? _connectionStatus;
  Color? _connectionStatusColor;
  String? _bootstrapStatus;
  Color? _bootstrapStatusColor;

  @override
  void initState() {
    super.initState();
    _serverController = TextEditingController(text: widget.apiClient.baseUrl);
    _apiKeyController = TextEditingController(text: widget.apiClient.apiKey);
  }

  @override
  void dispose() {
    _loginController.dispose();
    _passwordController.dispose();
    _serverController.dispose();
    _apiKeyController.dispose();
    _bootstrapLoginController.dispose();
    _bootstrapPasswordController.dispose();
    _bootstrapFullNameController.dispose();
    super.dispose();
  }

  void _applyConnectionLocally() {
    widget.apiClient.updateConfig(
      baseUrl: normalizeBaseUrl(_serverController.text),
      apiKey: _apiKeyController.text.trim(),
    );
  }

  String _readableError(Object error) {
    final text = error.toString();
    if (text.contains('401')) {
      return 'Доступ запрещен. Проверьте API-ключ или логин/пароль.';
    }
    if (text.contains('403')) {
      return 'Недостаточно прав для этого действия.';
    }
    if (text.contains('404')) {
      return 'Адрес сервера неверный или сервис не запущен.';
    }
    if (text.contains('409')) {
      return 'Логин уже занят.';
    }
    if (text.contains('400')) {
      return 'Некорректные данные запроса.';
    }
    return text;
  }

  Future<void> _saveConnection() async {
    final url = normalizeBaseUrl(_serverController.text);
    final apiKey = _apiKeyController.text.trim();
    if (url.isEmpty) {
      setState(() {
        _connectionStatus = 'Укажите адрес сервера';
        _connectionStatusColor = const Color(0xFFB00020);
      });
      return;
    }

    _applyConnectionLocally();
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(prefBackendUrl, url);
    await prefs.setString(prefBackendApiKey, apiKey);

    if (!mounted) {
      return;
    }
    setState(() {
      _connectionStatus = 'Подключение сохранено';
      _connectionStatusColor = const Color(0xFF2E7D32);
    });
  }

  Future<void> _submit() async {
    if (_busy) {
      return;
    }
    final login = _loginController.text.trim();
    final password = _passwordController.text;
    final url = normalizeBaseUrl(_serverController.text);
    if (url.isEmpty) {
      setState(() {
        _error = 'Сначала укажите адрес сервера в разделе "Подключение к серверу"';
      });
      return;
    }
    if (login.isEmpty || password.isEmpty) {
      setState(() {
        _error = 'Введите логин и пароль';
      });
      return;
    }

    _applyConnectionLocally();
    setState(() {
      _busy = true;
      _error = null;
    });

    try {
      final result =
          await widget.apiClient.login(login: login, password: password);
      await widget.onLoggedIn(result);
    } catch (e) {
      setState(() {
        _error = _readableError(e);
      });
    } finally {
      if (mounted) {
        setState(() {
          _busy = false;
        });
      }
    }
  }

  Future<void> _createBootstrapAdmin() async {
    if (_bootstrapBusy) {
      return;
    }
    final url = normalizeBaseUrl(_serverController.text);
    final login = _bootstrapLoginController.text.trim();
    final password = _bootstrapPasswordController.text;
    final fullName = _bootstrapFullNameController.text.trim();

    if (url.isEmpty) {
      setState(() {
        _bootstrapStatus = 'Сначала настройте адрес сервера';
        _bootstrapStatusColor = const Color(0xFFB00020);
      });
      return;
    }
    if (_apiKeyController.text.trim().isEmpty) {
      setState(() {
        _bootstrapStatus =
            'Нужен API-ключ. Добавьте его в разделе "Подключение к серверу".';
        _bootstrapStatusColor = const Color(0xFFB00020);
      });
      return;
    }
    if (login.isEmpty || password.length < 6) {
      setState(() {
        _bootstrapStatus = 'Укажите логин и пароль минимум 6 символов';
        _bootstrapStatusColor = const Color(0xFFB00020);
      });
      return;
    }

    _applyConnectionLocally();
    setState(() {
      _bootstrapBusy = true;
      _bootstrapStatus = null;
    });

    try {
      await widget.apiClient.createManagedUser(
        login: login,
        password: password,
        role: 'admin',
        fullName: fullName.isEmpty ? null : fullName,
      );
      if (!mounted) {
        return;
      }
      setState(() {
        _bootstrapStatus = 'Администратор создан. Теперь войдите под этим логином.';
        _bootstrapStatusColor = const Color(0xFF2E7D32);
        _bootstrapPasswordController.clear();
      });
      _loginController.text = login;
      _passwordController.clear();
    } catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _bootstrapStatus = 'Не удалось создать админа: ${_readableError(e)}';
        _bootstrapStatusColor = const Color(0xFFB00020);
      });
    } finally {
      if (mounted) {
        setState(() {
          _bootstrapBusy = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final color = theme.colorScheme;
    return Scaffold(
      body: Container(
        decoration: BoxDecoration(
          gradient: LinearGradient(
            colors: [
              color.primary.withValues(alpha: 0.18),
              color.surface,
              color.secondary.withValues(alpha: 0.12),
            ],
            begin: Alignment.topLeft,
            end: Alignment.bottomRight,
          ),
        ),
        child: SafeArea(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(16),
            child: Center(
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 420),
                child: Column(
                  children: [
                    Card(
                      child: Padding(
                        padding: const EdgeInsets.all(18),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text('ServeOne',
                                style: theme.textTheme.headlineMedium),
                            const SizedBox(height: 6),
                            Text('Вход в систему',
                                style: theme.textTheme.titleMedium),
                            const SizedBox(height: 14),
                            TextField(
                              controller: _loginController,
                              textInputAction: TextInputAction.next,
                              decoration: const InputDecoration(
                                labelText: 'Логин',
                                hintText: 'admin',
                              ),
                            ),
                            const SizedBox(height: 10),
                            TextField(
                              controller: _passwordController,
                              obscureText: _hidePassword,
                              onSubmitted: (_) => _submit(),
                              decoration: InputDecoration(
                                labelText: 'Пароль',
                                suffixIcon: IconButton(
                                  onPressed: () => setState(
                                      () => _hidePassword = !_hidePassword),
                                  icon: Icon(_hidePassword
                                      ? Icons.visibility
                                      : Icons.visibility_off),
                                ),
                              ),
                            ),
                            if (_error != null) ...[
                              const SizedBox(height: 12),
                              Text(
                                _error!,
                                style: TextStyle(
                                  color: theme.brightness == Brightness.dark
                                      ? const Color(0xFFFFA3A3)
                                      : const Color(0xFFB00020),
                                  fontWeight: FontWeight.w600,
                                ),
                              ),
                            ],
                            const SizedBox(height: 14),
                            SizedBox(
                              width: double.infinity,
                              child: FilledButton.icon(
                                onPressed: _busy ? null : _submit,
                                icon: _busy
                                    ? const SizedBox(
                                        width: 16,
                                        height: 16,
                                        child: CircularProgressIndicator(
                                            strokeWidth: 2),
                                      )
                                    : const Icon(Icons.login_rounded),
                                label: Text(_busy ? 'Вход...' : 'Войти'),
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                    const SizedBox(height: 12),
                    Card(
                      child: ExpansionTile(
                        title: const Text('Подключение к серверу'),
                        subtitle: const Text(
                            'Укажите URL backend и API-ключ, затем сохраните'),
                        childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
                        children: [
                          TextField(
                            controller: _serverController,
                            keyboardType: TextInputType.url,
                            decoration: const InputDecoration(
                              labelText: 'Адрес сервера',
                              hintText: 'https://your-api.example.com',
                            ),
                          ),
                          const SizedBox(height: 10),
                          TextField(
                            controller: _apiKeyController,
                            obscureText: _hideApiKey,
                            decoration: InputDecoration(
                              labelText: 'API-ключ (для админ-действий)',
                              suffixIcon: IconButton(
                                onPressed: () =>
                                    setState(() => _hideApiKey = !_hideApiKey),
                                icon: Icon(_hideApiKey
                                    ? Icons.visibility
                                    : Icons.visibility_off),
                              ),
                            ),
                          ),
                          if (_connectionStatus != null) ...[
                            const SizedBox(height: 8),
                            Text(
                              _connectionStatus!,
                              style: TextStyle(
                                color: _connectionStatusColor ??
                                    theme.colorScheme.primary,
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                          ],
                          const SizedBox(height: 12),
                          SizedBox(
                            width: double.infinity,
                            child: OutlinedButton.icon(
                              onPressed: _saveConnection,
                              icon: const Icon(Icons.save_outlined),
                              label: const Text('Сохранить подключение'),
                            ),
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(height: 12),
                    Card(
                      child: ExpansionTile(
                        title: const Text('Первый запуск: создать администратора'),
                        subtitle: const Text(
                            'Только для владельца сервера. Нужен API-ключ выше.'),
                        childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
                        children: [
                          TextField(
                            controller: _bootstrapLoginController,
                            decoration: const InputDecoration(
                              labelText: 'Логин администратора',
                              hintText: 'admin',
                            ),
                          ),
                          const SizedBox(height: 10),
                          TextField(
                            controller: _bootstrapPasswordController,
                            obscureText: _hideBootstrapPassword,
                            decoration: InputDecoration(
                              labelText: 'Пароль',
                              suffixIcon: IconButton(
                                onPressed: () => setState(() =>
                                    _hideBootstrapPassword =
                                        !_hideBootstrapPassword),
                                icon: Icon(_hideBootstrapPassword
                                    ? Icons.visibility
                                    : Icons.visibility_off),
                              ),
                            ),
                          ),
                          const SizedBox(height: 10),
                          TextField(
                            controller: _bootstrapFullNameController,
                            decoration: const InputDecoration(
                              labelText: 'Имя (необязательно)',
                            ),
                          ),
                          if (_bootstrapStatus != null) ...[
                            const SizedBox(height: 8),
                            Text(
                              _bootstrapStatus!,
                              style: TextStyle(
                                color:
                                    _bootstrapStatusColor ?? theme.colorScheme.primary,
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                          ],
                          const SizedBox(height: 12),
                          SizedBox(
                            width: double.infinity,
                            child: FilledButton.icon(
                              onPressed:
                                  _bootstrapBusy ? null : _createBootstrapAdmin,
                              icon: _bootstrapBusy
                                  ? const SizedBox(
                                      width: 16,
                                      height: 16,
                                      child: CircularProgressIndicator(
                                          strokeWidth: 2),
                                    )
                                  : const Icon(Icons.admin_panel_settings_outlined),
                              label: Text(_bootstrapBusy
                                  ? 'Создание...'
                                  : 'Создать администратора'),
                            ),
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
