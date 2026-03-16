import 'package:flutter/material.dart';

import '../../core/api_client.dart';
import '../../core/theme/app_theme.dart';
import '../communication/communication_page.dart';
import '../dashboard/dashboard_page.dart';
import '../rotation/rotation_page.dart';
import '../settings/settings_page.dart';
import '../team/team_page.dart';

class AppShell extends StatefulWidget {
  const AppShell({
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
  State<AppShell> createState() => _AppShellState();
}

class _AppShellState extends State<AppShell> {
  int _index = 0;
  static const _titles = [
    'Панель служения',
    'Распределение',
    'Команда',
    'Связь',
    'Настройки',
  ];

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final color = theme.colorScheme;
    final isDark = theme.brightness == Brightness.dark;
    final bgA = switch (widget.themeVariant) {
      AppThemeVariant.skyRed => const Color(0xFFF4F7FF),
      AppThemeVariant.neoLight => const Color(0xFFDCE3EA),
      AppThemeVariant.neonDark => const Color(0xFF181A3A),
      AppThemeVariant.monoDark => const Color(0xFF0F1012),
      AppThemeVariant.blackRed => const Color(0xFF0F0D10),
    };
    final bgB = switch (widget.themeVariant) {
      AppThemeVariant.skyRed => const Color(0xFFEAF0FF),
      AppThemeVariant.neoLight => const Color(0xFFD2DBE5),
      AppThemeVariant.neonDark => const Color(0xFF222754),
      AppThemeVariant.monoDark => const Color(0xFF16181C),
      AppThemeVariant.blackRed => const Color(0xFF191217),
    };
    final shellSurface = switch (widget.themeVariant) {
      AppThemeVariant.skyRed => const Color(0xFFF7FAFF),
      AppThemeVariant.neoLight => const Color(0xFFE7EDF3),
      AppThemeVariant.neonDark => const Color(0xFF1E224A),
      AppThemeVariant.monoDark => const Color(0xFF1A1C20),
      AppThemeVariant.blackRed => const Color(0xFF1A1419),
    };
    final shellOutline = switch (widget.themeVariant) {
      AppThemeVariant.skyRed => color.primary.withValues(alpha: 0.2),
      AppThemeVariant.neoLight => const Color(0xFFBAC5D2),
      AppThemeVariant.neonDark => const Color(0xFF363B73),
      AppThemeVariant.monoDark => const Color(0xFF303238),
      AppThemeVariant.blackRed => const Color(0xFF3A2731),
    };

    final pages = [
      DashboardPage(apiClient: widget.apiClient),
      RotationPage(apiClient: widget.apiClient),
      const TeamPage(),
      const CommunicationPage(),
      SettingsPage(
        apiClient: widget.apiClient,
        themeVariant: widget.themeVariant,
        onThemeChanged: widget.onThemeChanged,
        currentUserLogin: widget.currentUserLogin,
        currentUserRole: widget.currentUserRole,
        currentUserFullName: widget.currentUserFullName,
        onLogout: widget.onLogout,
      ),
    ];

    return Scaffold(
      body: Container(
        decoration: BoxDecoration(
          gradient: LinearGradient(
            colors: [
              bgA,
              bgB,
              color.primary.withValues(alpha: 0.15),
            ],
            begin: Alignment.topCenter,
            end: Alignment.bottomCenter,
          ),
        ),
        child: SafeArea(
          bottom: false,
          child: Column(
            children: [
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 6, 16, 4),
                child: Row(
                  children: [
                    Expanded(
                      child: Text(
                        'ServeOne',
                        style: theme.textTheme.titleLarge?.copyWith(
                          fontWeight: FontWeight.w800,
                        ),
                      ),
                    ),
                    const SizedBox(width: 10),
                    CircleAvatar(
                      radius: 18,
                      backgroundColor: color.secondary,
                      foregroundColor: Colors.white,
                      child: Text(
                        (widget.currentUserFullName?.isNotEmpty == true
                                ? widget.currentUserFullName!
                                : widget.currentUserLogin)
                            .substring(0, 1)
                            .toUpperCase(),
                      ),
                    ),
                  ],
                ),
              ),
              Padding(
                padding: const EdgeInsets.fromLTRB(18, 6, 18, 2),
                child: Row(
                  children: [
                    Expanded(
                      child: Text(
                        _titles[_index],
                        style: Theme.of(context).textTheme.headlineMedium,
                      ),
                    ),
                    if (_index == 1)
                      Chip(
                        backgroundColor: isDark
                            ? color.primary.withValues(alpha: 0.22)
                            : color.primary.withValues(alpha: 0.14),
                        avatar: Icon(
                          Icons.sync_alt,
                          color: isDark ? Colors.white : color.primary,
                          size: 18,
                        ),
                        label: Text(
                          'Ротация',
                          style: TextStyle(
                            color: isDark ? Colors.white : color.primary,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                  ],
                ),
              ),
              Expanded(
                child: Container(
                  margin: const EdgeInsets.fromLTRB(10, 8, 10, 0),
                  decoration: BoxDecoration(
                    color: shellSurface.withValues(alpha: isDark ? 0.94 : 0.98),
                    borderRadius:
                        const BorderRadius.vertical(top: Radius.circular(30)),
                    boxShadow: [
                      BoxShadow(
                        color: isDark
                            ? const Color(0x24000000)
                            : const Color(0x1E4566D2),
                        blurRadius: 20,
                        offset: const Offset(0, -2),
                      ),
                    ],
                  ),
                  child: ClipRRect(
                    borderRadius:
                        const BorderRadius.vertical(top: Radius.circular(30)),
                    child: IndexedStack(index: _index, children: pages),
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
      bottomNavigationBar: Container(
        color: bgA,
        padding: const EdgeInsets.fromLTRB(10, 0, 10, 12),
        child: Container(
          decoration: BoxDecoration(
            color: switch (widget.themeVariant) {
              AppThemeVariant.skyRed => Colors.white.withValues(alpha: 0.9),
              AppThemeVariant.neoLight =>
                const Color(0xFFE6ECF2).withValues(alpha: 0.92),
              AppThemeVariant.neonDark =>
                const Color(0xFF222752).withValues(alpha: 0.92),
              AppThemeVariant.monoDark =>
                const Color(0xFF1A1C20).withValues(alpha: 0.94),
              AppThemeVariant.blackRed =>
                const Color(0xFF1A1419).withValues(alpha: 0.94),
            },
            borderRadius: BorderRadius.circular(24),
            border: Border.all(color: shellOutline),
            boxShadow: [
              BoxShadow(
                color:
                    isDark ? const Color(0x25000000) : const Color(0x1A4566D2),
                blurRadius: 18,
                offset: const Offset(0, 6),
              ),
            ],
          ),
          child: NavigationBar(
            backgroundColor: Colors.transparent,
            height: 70,
            selectedIndex: _index,
            onDestinationSelected: (value) => setState(() => _index = value),
            destinations: const [
              NavigationDestination(
                  icon: Icon(Icons.dashboard_outlined),
                  selectedIcon: Icon(Icons.dashboard),
                  label: 'Главная'),
              NavigationDestination(
                  icon: Icon(Icons.schedule_outlined),
                  selectedIcon: Icon(Icons.schedule),
                  label: 'Ротация'),
              NavigationDestination(
                  icon: Icon(Icons.groups_outlined),
                  selectedIcon: Icon(Icons.groups),
                  label: 'Команда'),
              NavigationDestination(
                  icon: Icon(Icons.campaign_outlined),
                  selectedIcon: Icon(Icons.campaign),
                  label: 'Связь'),
              NavigationDestination(
                  icon: Icon(Icons.tune_outlined),
                  selectedIcon: Icon(Icons.tune),
                  label: 'Настройки'),
            ],
          ),
        ),
      ),
    );
  }
}
