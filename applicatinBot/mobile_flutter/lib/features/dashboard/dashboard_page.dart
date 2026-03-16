import 'package:flutter/material.dart';

import '../../core/api_client.dart';

class DashboardPage extends StatefulWidget {
  const DashboardPage({super.key, required this.apiClient});

  final ApiClient apiClient;

  @override
  State<DashboardPage> createState() => _DashboardPageState();
}

class _DashboardPageState extends State<DashboardPage> {
  bool _loading = true;
  String _health = 'неизвестно';
  int _usersCount = 0;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
    });
    try {
      final health = await widget.apiClient.getHealth();
      final users = await widget.apiClient.getUsers();
      setState(() {
        _health = '${health['status']}';
        _usersCount = users.length;
      });
    } catch (_) {
      setState(() {
        _health = 'недоступен';
        _usersCount = 0;
      });
    } finally {
      setState(() {
        _loading = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = Theme.of(context).colorScheme;
    final isDark = theme.brightness == Brightness.dark;
    final text = Theme.of(context).textTheme;
    return RefreshIndicator(
      onRefresh: _load,
      child: CustomScrollView(
        slivers: [
          SliverToBoxAdapter(
            child: Container(
              margin: const EdgeInsets.fromLTRB(16, 12, 16, 8),
              padding: const EdgeInsets.all(18),
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(28),
                gradient: LinearGradient(
                  colors: [
                    isDark ? const Color(0xFF2A3A83) : const Color(0xFF4B69D7),
                    isDark ? const Color(0xFF2C4A92) : const Color(0xFF5E7AF0),
                    scheme.secondary.withValues(alpha: isDark ? 0.35 : 0.8),
                  ],
                  begin: Alignment.topLeft,
                  end: Alignment.bottomRight,
                ),
                boxShadow: [
                  BoxShadow(
                    color: isDark
                        ? const Color(0x20000000)
                        : const Color(0x264566D2),
                    blurRadius: 20,
                    offset: const Offset(0, 10),
                  ),
                ],
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Container(
                        width: 44,
                        height: 44,
                        decoration: BoxDecoration(
                          color: Colors.white.withValues(alpha: 0.22),
                          borderRadius: BorderRadius.circular(15),
                        ),
                        child: const Icon(Icons.rocket_launch_rounded,
                            color: Colors.white),
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Text(
                          'Управление медиа-служением',
                          style: text.headlineMedium
                              ?.copyWith(color: Colors.white),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 8),
                  Text(
                    'Единый центр планирования служений, команды и уведомлений.',
                    style: text.bodyMedium
                        ?.copyWith(color: Colors.white.withValues(alpha: 0.95)),
                  ),
                  const SizedBox(height: 14),
                  Align(
                    alignment: Alignment.centerLeft,
                    child: ElevatedButton.icon(
                      onPressed: () {},
                      icon: const Icon(Icons.play_arrow_rounded),
                      label: const Text('Быстрый запуск'),
                      style: ElevatedButton.styleFrom(
                        backgroundColor:
                            isDark ? const Color(0xFF00E4C6) : scheme.secondary,
                        foregroundColor:
                            isDark ? const Color(0xFF13213A) : Colors.white,
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ),
          SliverPadding(
            padding: const EdgeInsets.all(16),
            sliver: SliverList(
              delegate: SliverChildListDelegate([
                const SizedBox(height: 2),
                const Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    _QuickPill(
                        icon: Icons.videocam_rounded, label: 'Трансляция'),
                    _QuickPill(icon: Icons.mic_rounded, label: 'Звук'),
                    _QuickPill(icon: Icons.camera_alt_rounded, label: 'Камеры'),
                    _QuickPill(icon: Icons.lightbulb_rounded, label: 'Свет'),
                  ],
                ),
                const SizedBox(height: 14),
                Row(
                  children: [
                    Expanded(
                      child: _MetricTile(
                        title: 'Сервер',
                        value: _health,
                        loading: _loading,
                      ),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: _MetricTile(
                        title: 'Участники',
                        value: '$_usersCount',
                        loading: _loading,
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 12),
                const _ModuleTile(
                  title: 'Перенос функционала бота',
                  subtitle:
                      'Ротации, фиксации, напарники, RSVP, дни рождения, очистка чата и админ-сценарии.',
                ),
                const SizedBox(height: 12),
                const _ModuleTile(
                  title: 'Расширение',
                  subtitle:
                      'Мобильные админ-действия, аналитика и гибкие уведомления.',
                ),
              ]),
            ),
          ),
        ],
      ),
    );
  }
}

class _MetricTile extends StatelessWidget {
  const _MetricTile(
      {required this.title, required this.value, required this.loading});

  final String title;
  final String value;
  final bool loading;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(title, style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 8),
            if (loading)
              const SizedBox(
                  height: 24,
                  child: Align(
                      alignment: Alignment.centerLeft,
                      child: CircularProgressIndicator(strokeWidth: 2)))
            else
              Row(
                children: [
                  Container(
                    width: 10,
                    height: 10,
                    decoration: BoxDecoration(
                      color: value == 'ok' ? Colors.green : scheme.secondary,
                      shape: BoxShape.circle,
                    ),
                  ),
                  const SizedBox(width: 8),
                  Text(value, style: Theme.of(context).textTheme.titleLarge),
                ],
              ),
          ],
        ),
      ),
    );
  }
}

class _ModuleTile extends StatelessWidget {
  const _ModuleTile({required this.title, required this.subtitle});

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

class _QuickPill extends StatelessWidget {
  const _QuickPill({required this.icon, required this.label});

  final IconData icon;
  final String label;

  @override
  Widget build(BuildContext context) {
    final color = Theme.of(context).colorScheme;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
      decoration: BoxDecoration(
        color: Theme.of(context).cardColor,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: color.primary.withValues(alpha: 0.15)),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon, size: 18, color: color.primary),
          const SizedBox(width: 6),
          Text(label, style: const TextStyle(fontWeight: FontWeight.w600)),
        ],
      ),
    );
  }
}
