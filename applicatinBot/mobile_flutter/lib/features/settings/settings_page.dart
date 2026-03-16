import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../../core/app_config.dart';
import '../../core/api_client.dart';
import '../../core/theme/app_theme.dart';

class SettingsPage extends StatefulWidget {
  const SettingsPage({
    super.key,
    required this.apiClient,
    required this.themeVariant,
    required this.onThemeChanged,
    required this.currentUserLogin,
    required this.currentUserRole,
    required this.onLogout,
    this.currentUserFullName,
  });

  final ApiClient apiClient;
  final AppThemeVariant themeVariant;
  final ValueChanged<AppThemeVariant> onThemeChanged;
  final String currentUserLogin;
  final String currentUserRole;
  final String? currentUserFullName;
  final Future<void> Function() onLogout;

  @override
  State<SettingsPage> createState() => _SettingsPageState();
}

class _SettingsPageState extends State<SettingsPage> {
  late final TextEditingController _urlController;
  late final TextEditingController _apiKeyController;
  late final TextEditingController _userIdController;
  late final TextEditingController _newLoginController;
  late final TextEditingController _newPasswordController;
  late final TextEditingController _newFullNameController;
  bool _busy = false;
  bool _adminBusy = false;
  bool _hideApiKey = true;
  bool _hideNewPassword = true;
  bool _showSectionSearchFuture = false;
  String? _statusText;
  Color? _statusColor;
  String _newRole = 'user';
  List<AuthUser> _managedUsers = <AuthUser>[];
  String? _adminError;

  bool get _isAdmin => widget.currentUserRole == 'admin';

  @override
  void initState() {
    super.initState();
    _urlController = TextEditingController(text: widget.apiClient.baseUrl);
    _apiKeyController = TextEditingController(text: widget.apiClient.apiKey);
    _userIdController =
        TextEditingController(text: '${widget.apiClient.actingUserId}');
    _newLoginController = TextEditingController();
    _newPasswordController = TextEditingController();
    _newFullNameController = TextEditingController();
    _loadUiPrefs();
    if (_isAdmin) {
      _loadManagedUsers();
    }
  }

  @override
  void dispose() {
    _urlController.dispose();
    _apiKeyController.dispose();
    _userIdController.dispose();
    _newLoginController.dispose();
    _newPasswordController.dispose();
    _newFullNameController.dispose();
    super.dispose();
  }

  bool get _isLocalhost {
    final url = _urlController.text.trim().toLowerCase();
    return url.contains('localhost') || url.contains('127.0.0.1');
  }

  Future<void> _loadUiPrefs() async {
    final prefs = await SharedPreferences.getInstance();
    if (!mounted) {
      return;
    }
    setState(() {
      _showSectionSearchFuture = prefs.getBool(prefShowSectionSearch) ?? false;
    });
  }

  Future<void> _setSectionSearchFuture(bool value) async {
    setState(() {
      _showSectionSearchFuture = value;
    });
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(prefShowSectionSearch, value);
  }

  Future<void> _save() async {
    if (_busy) {
      return;
    }
    final rawUrl = _urlController.text.trim();
    final url = normalizeBaseUrl(rawUrl);
    final apiKey = _apiKeyController.text.trim();
    final userId = int.tryParse(_userIdController.text.trim()) ?? 0;

    if (url.isEmpty) {
      setState(() {
        _statusText = 'Укажите адрес сервера, например https://api.example.com';
        _statusColor = Colors.red;
      });
      return;
    }

    setState(() {
      _busy = true;
      _statusText = null;
    });
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(prefBackendUrl, url);
      await prefs.setString(prefBackendApiKey, apiKey);
      await prefs.setInt(prefActingUserId, userId);

      widget.apiClient.updateConfig(
        baseUrl: url,
        apiKey: apiKey,
        actingUserId: userId,
      );

      setState(() {
        _statusText = 'Настройки сохранены';
        _statusColor = Colors.green;
      });
    } finally {
      if (mounted) {
        setState(() {
          _busy = false;
        });
      }
    }
  }

  Future<void> _checkConnection() async {
    if (_busy) {
      return;
    }
    final url = normalizeBaseUrl(_urlController.text);
    final apiKey = _apiKeyController.text.trim();
    final userId = int.tryParse(_userIdController.text.trim()) ?? 0;

    if (url.isEmpty) {
      setState(() {
        _statusText = 'Сначала укажите адрес сервера';
        _statusColor = Colors.red;
      });
      return;
    }

    setState(() {
      _busy = true;
      _statusText = 'Проверяю соединение...';
      _statusColor = null;
    });

    try {
      final tempClient =
          ApiClient(baseUrl: url, apiKey: apiKey, actingUserId: userId);
      final health = await tempClient.getHealth();
      final service = '${health['service'] ?? 'unknown'}';
      setState(() {
        _statusText = 'Сервер доступен: $service';
        _statusColor = Colors.green;
      });
    } catch (e) {
      setState(() {
        _statusText = 'Нет соединения: $e';
        _statusColor = Colors.red;
      });
    } finally {
      if (mounted) {
        setState(() {
          _busy = false;
        });
      }
    }
  }

  Future<void> _loadManagedUsers() async {
    setState(() {
      _adminBusy = true;
      _adminError = null;
    });
    try {
      final users = await widget.apiClient.getManagedUsers();
      if (!mounted) {
        return;
      }
      setState(() {
        _managedUsers = users;
      });
    } catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _adminError = 'Не удалось загрузить пользователей: $e';
      });
    } finally {
      if (mounted) {
        setState(() {
          _adminBusy = false;
        });
      }
    }
  }

  Future<void> _createManagedUser() async {
    final login = _newLoginController.text.trim();
    final password = _newPasswordController.text;
    final fullName = _newFullNameController.text.trim();
    if (login.isEmpty || password.length < 6) {
      setState(() {
        _adminError = 'Укажите логин и пароль минимум 6 символов';
      });
      return;
    }
    setState(() {
      _adminBusy = true;
      _adminError = null;
    });
    try {
      final created = await widget.apiClient.createManagedUser(
        login: login,
        password: password,
        role: _newRole,
        fullName: fullName.isEmpty ? null : fullName,
      );
      if (!mounted) {
        return;
      }
      setState(() {
        _managedUsers = [..._managedUsers, created]..sort((a, b) => a.userId.compareTo(b.userId));
        _newLoginController.clear();
        _newPasswordController.clear();
        _newFullNameController.clear();
        _newRole = 'user';
      });
    } catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _adminError = 'Ошибка создания: $e';
      });
    } finally {
      if (mounted) {
        setState(() {
          _adminBusy = false;
        });
      }
    }
  }

  Future<void> _toggleRole(AuthUser user) async {
    final nextRole = user.role == 'admin' ? 'user' : 'admin';
    setState(() {
      _adminBusy = true;
      _adminError = null;
    });
    try {
      final updated = await widget.apiClient.updateManagedUser(
        userId: user.userId,
        role: nextRole,
      );
      if (!mounted) {
        return;
      }
      setState(() {
        _managedUsers = _managedUsers.map((u) => u.userId == user.userId ? updated : u).toList();
      });
    } catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _adminError = 'Ошибка смены роли: $e';
      });
    } finally {
      if (mounted) {
        setState(() {
          _adminBusy = false;
        });
      }
    }
  }

  Future<void> _toggleActive(AuthUser user) async {
    setState(() {
      _adminBusy = true;
      _adminError = null;
    });
    try {
      final updated = await widget.apiClient.updateManagedUser(
        userId: user.userId,
        isActive: !user.isActive,
      );
      if (!mounted) {
        return;
      }
      setState(() {
        _managedUsers = _managedUsers.map((u) => u.userId == user.userId ? updated : u).toList();
      });
    } catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _adminError = 'Ошибка смены активности: $e';
      });
    } finally {
      if (mounted) {
        setState(() {
          _adminBusy = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    final scheme = Theme.of(context).colorScheme;
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 16, 16, 24),
      children: [
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('Тема интерфейса', style: text.titleLarge),
                const SizedBox(height: 10),
                Wrap(
                  spacing: 10,
                  runSpacing: 10,
                  children: [
                    for (final variant in AppThemeVariant.values)
                      _ThemeVariantChip(
                        title: themeVariantTitle(variant),
                        selected: widget.themeVariant == variant,
                        variant: variant,
                        onTap: () => widget.onThemeChanged(variant),
                      ),
                  ],
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 12),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('Аккаунт', style: text.titleLarge),
                const SizedBox(height: 8),
                Text('Логин: ${widget.currentUserLogin}'),
                Text('Роль: ${widget.currentUserRole}'),
                if (widget.currentUserFullName != null &&
                    widget.currentUserFullName!.isNotEmpty)
                  Text('Имя: ${widget.currentUserFullName}'),
                const SizedBox(height: 10),
                OutlinedButton.icon(
                  onPressed: _busy ? null : widget.onLogout,
                  icon: const Icon(Icons.logout),
                  label: const Text('Выйти'),
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 12),
        if (_isAdmin) ...[
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('Пользователи (админ)', style: text.titleLarge),
                  const SizedBox(height: 10),
                  TextField(
                    controller: _newLoginController,
                    decoration: const InputDecoration(
                      labelText: 'Логин нового пользователя',
                      hintText: 'user01',
                    ),
                  ),
                  const SizedBox(height: 8),
                  TextField(
                    controller: _newPasswordController,
                    obscureText: _hideNewPassword,
                    decoration: InputDecoration(
                      labelText: 'Пароль',
                      suffixIcon: IconButton(
                        onPressed: () => setState(() => _hideNewPassword = !_hideNewPassword),
                        icon: Icon(_hideNewPassword ? Icons.visibility : Icons.visibility_off),
                      ),
                    ),
                  ),
                  const SizedBox(height: 8),
                  TextField(
                    controller: _newFullNameController,
                    decoration: const InputDecoration(
                      labelText: 'Имя (необязательно)',
                    ),
                  ),
                  const SizedBox(height: 8),
                  DropdownButtonFormField<String>(
                    key: ValueKey<String>(_newRole),
                    initialValue: _newRole,
                    decoration: const InputDecoration(labelText: 'Роль'),
                    items: const [
                      DropdownMenuItem(value: 'user', child: Text('Пользователь')),
                      DropdownMenuItem(value: 'admin', child: Text('Админ')),
                      DropdownMenuItem(value: 'media', child: Text('Медиа')),
                      DropdownMenuItem(value: 'sound', child: Text('Звук')),
                    ],
                    onChanged: (value) {
                      if (value != null) {
                        setState(() {
                          _newRole = value;
                        });
                      }
                    },
                  ),
                  const SizedBox(height: 10),
                  Wrap(
                    spacing: 10,
                    runSpacing: 10,
                    children: [
                      FilledButton.icon(
                        onPressed: _adminBusy ? null : _createManagedUser,
                        icon: const Icon(Icons.person_add_alt_1),
                        label: const Text('Создать пользователя'),
                      ),
                      OutlinedButton.icon(
                        onPressed: _adminBusy ? null : _loadManagedUsers,
                        icon: const Icon(Icons.refresh),
                        label: const Text('Обновить список'),
                      ),
                    ],
                  ),
                  if (_adminError != null) ...[
                    const SizedBox(height: 8),
                    Text(
                      _adminError!,
                      style: const TextStyle(color: Colors.red, fontWeight: FontWeight.w600),
                    ),
                  ],
                  const SizedBox(height: 10),
                  if (_adminBusy)
                    const Padding(
                      padding: EdgeInsets.symmetric(vertical: 10),
                      child: Center(child: CircularProgressIndicator()),
                    ),
                  if (_managedUsers.isNotEmpty)
                    ..._managedUsers.map(
                      (u) => Padding(
                        padding: const EdgeInsets.only(bottom: 8),
                        child: _ManagedUserTile(
                          user: u,
                          onToggleRole: () => _toggleRole(u),
                          onToggleActive: () => _toggleActive(u),
                        ),
                      ),
                    ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 12),
        ],
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('Сервер и синхронизация', style: text.titleLarge),
                const SizedBox(height: 10),
                TextField(
                  controller: _urlController,
                  keyboardType: TextInputType.url,
                  decoration: const InputDecoration(
                    labelText: 'Адрес сервера',
                    hintText: 'https://api.your-domain.com',
                  ),
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: _apiKeyController,
                  obscureText: _hideApiKey,
                  decoration: InputDecoration(
                    labelText: 'API-ключ (если включен на сервере)',
                    suffixIcon: IconButton(
                      onPressed: () =>
                          setState(() => _hideApiKey = !_hideApiKey),
                      icon: Icon(_hideApiKey
                          ? Icons.visibility
                          : Icons.visibility_off),
                    ),
                  ),
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: _userIdController,
                  keyboardType: TextInputType.number,
                  decoration: const InputDecoration(
                    labelText: 'ID администратора в приложении',
                    hintText: '0',
                  ),
                ),
                const SizedBox(height: 12),
                if (_isLocalhost)
                  Container(
                    padding: const EdgeInsets.all(10),
                    decoration: BoxDecoration(
                      color: const Color(0xFFFFF3E6),
                      borderRadius: BorderRadius.circular(14),
                      border: Border.all(color: const Color(0xFFF2C28C)),
                    ),
                    child: const Text(
                      'Для телефона localhost/127.0.0.1 не работает. Нужен публичный URL или IP вашего Windows-сервера.',
                    ),
                  ),
                if (_statusText != null) ...[
                  const SizedBox(height: 10),
                  Text(
                    _statusText!,
                    style: TextStyle(
                      color: _statusColor ?? scheme.primary,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                ],
                const SizedBox(height: 14),
                Wrap(
                  spacing: 10,
                  runSpacing: 10,
                  children: [
                    FilledButton.icon(
                      onPressed: _busy ? null : _save,
                      icon: const Icon(Icons.save),
                      label: const Text('Сохранить'),
                    ),
                    OutlinedButton.icon(
                      onPressed: _busy ? null : _checkConnection,
                      icon: const Icon(Icons.wifi_tethering_rounded),
                      label: const Text('Проверить связь'),
                    ),
                  ],
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 12),
        Card(
          child: SwitchListTile(
            value: _showSectionSearchFuture,
            onChanged: _setSectionSearchFuture,
            title: const Text('Поиск разделов (на будущее)'),
            subtitle: const Text(
              'Поиск скрыт из верхней панели. Можно включить для будущих версий.',
            ),
          ),
        ),
        const SizedBox(height: 12),
        const _FeatureCard(
          title: 'Параметры служения',
          subtitle: 'Автозавершение, окна напоминаний и часовой пояс.',
        ),
        const SizedBox(height: 12),
        const _FeatureCard(
          title: 'Безопасность и доступ',
          subtitle:
              'Политики ролей, ключи API, журнал действий и контроль прав.',
        ),
      ],
    );
  }
}

class _FeatureCard extends StatelessWidget {
  const _FeatureCard({required this.title, required this.subtitle});

  final String title;
  final String subtitle;

  @override
  Widget build(BuildContext context) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(title, style: Theme.of(context).textTheme.titleLarge),
            const SizedBox(height: 8),
            Text(subtitle),
          ],
        ),
      ),
    );
  }
}

class _ManagedUserTile extends StatelessWidget {
  const _ManagedUserTile({
    required this.user,
    required this.onToggleRole,
    required this.onToggleActive,
  });

  final AuthUser user;
  final VoidCallback onToggleRole;
  final VoidCallback onToggleActive;

  @override
  Widget build(BuildContext context) {
    final color = Theme.of(context).colorScheme;
    return Container(
      padding: const EdgeInsets.all(10),
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: color.primary.withValues(alpha: 0.18)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            '${user.label} • ${user.login}',
            style: const TextStyle(fontWeight: FontWeight.w700),
          ),
          const SizedBox(height: 4),
          Text('ID: ${user.userId} • роль: ${user.role} • активен: ${user.isActive ? "да" : "нет"}'),
          const SizedBox(height: 8),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              OutlinedButton.icon(
                onPressed: onToggleRole,
                icon: const Icon(Icons.admin_panel_settings_outlined),
                label: Text(user.role == 'admin' ? 'Сделать user' : 'Сделать админом'),
              ),
              OutlinedButton.icon(
                onPressed: onToggleActive,
                icon: Icon(user.isActive ? Icons.block : Icons.check_circle_outline),
                label: Text(user.isActive ? 'Деактивировать' : 'Активировать'),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

class _ThemeVariantChip extends StatelessWidget {
  const _ThemeVariantChip({
    required this.title,
    required this.selected,
    required this.variant,
    required this.onTap,
  });

  final String title;
  final bool selected;
  final AppThemeVariant variant;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final color = Theme.of(context).colorScheme;
    final preview = switch (variant) {
      AppThemeVariant.skyRed => const [Color(0xFF4566D2), Color(0xFFE66573)],
      AppThemeVariant.neonDark => const [Color(0xFF00E4C6), Color(0xFF3E63FF)],
      AppThemeVariant.neoLight => const [Color(0xFF2F6DF6), Color(0xFFDFE6ED)],
      AppThemeVariant.monoDark => const [Color(0xFF111215), Color(0xFFE2E5ED)],
      AppThemeVariant.blackRed => const [Color(0xFF120E12), Color(0xFFE63946)],
    };

    return InkWell(
      borderRadius: BorderRadius.circular(16),
      onTap: onTap,
      child: AnimatedContainer(
        duration: const Duration(milliseconds: 180),
        width: 150,
        padding: const EdgeInsets.all(10),
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(16),
          border: Border.all(
            color: selected
                ? color.primary
                : color.primary.withValues(alpha: 0.22),
            width: selected ? 1.4 : 1,
          ),
          color: Theme.of(context).cardColor,
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Container(
              height: 40,
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(11),
                gradient: LinearGradient(colors: preview),
              ),
            ),
            const SizedBox(height: 8),
            Row(
              children: [
                Expanded(
                  child: Text(
                    title,
                    style: const TextStyle(fontWeight: FontWeight.w600),
                  ),
                ),
                if (selected)
                  Icon(Icons.check_circle, color: color.primary, size: 18),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
