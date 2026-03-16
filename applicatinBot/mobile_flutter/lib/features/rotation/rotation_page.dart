import 'package:flutter/material.dart';

import '../../core/api_client.dart';

const List<String> _positions = <String>[
  'Презентер',
  'Трансляция',
  'Atem Mini (оператор)',
  'Свет',
  'Камера 1',
  'Камера 2',
];

const String _partWorship = 'worship';
const String _partSermon = 'sermon';

class RotationPage extends StatefulWidget {
  const RotationPage({super.key, required this.apiClient});

  final ApiClient apiClient;

  @override
  State<RotationPage> createState() => _RotationPageState();
}

class _RotationPageState extends State<RotationPage> {
  static const Object _keep = Object();

  bool _loading = true;
  bool _actionBusy = false;
  String? _error;
  bool _demoMode = false;
  String _weekId = '';
  String _targetDateIso = '';
  String? _positionFilter;
  bool _onlyUnassigned = false;
  final Set<String> _expandedPositions = <String>{};

  List<CloudUser> _users = <CloudUser>[];
  Map<String, RotationSlot> _slotByPosition = <String, RotationSlot>{};

  List<String> get _visiblePositions {
    Iterable<String> list = _positions;
    if (_positionFilter != null) {
      list = list.where((p) => p == _positionFilter);
    }
    if (_onlyUnassigned) {
      list = list.where((p) => _slotFor(p).userId == null);
    }
    return list.toList();
  }

  void _openOnlyPosition(String position) {
    setState(() {
      _positionFilter = position;
      _expandedPositions
        ..clear()
        ..add(position);
    });
  }

  void _selectPrevNext(bool next) {
    final current = _positionFilter;
    if (current == null) {
      return;
    }
    final idx = _positions.indexOf(current);
    if (idx < 0) {
      return;
    }
    final step = next ? 1 : -1;
    final newIdx = (idx + step + _positions.length) % _positions.length;
    _openOnlyPosition(_positions[newIdx]);
  }

  List<CloudUser> get _eligibleUsers {
    final list = _users.where((u) => u.isActive && u.role != 'sound').toList();
    list.sort((a, b) => a.label.toLowerCase().compareTo(b.label.toLowerCase()));
    return list;
  }

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });

    try {
      final upcoming = await widget.apiClient.getUpcomingWeek();
      final users = await widget.apiClient.getUsersTyped();
      final rotation = await widget.apiClient.getRotation(upcoming.weekId);

      final slots = <String, RotationSlot>{
        for (final slot in rotation.slots) slot.position: slot,
      };

      setState(() {
        _demoMode = false;
        _weekId = upcoming.weekId;
        _targetDateIso = upcoming.targetDateIso;
        _users = users;
        _slotByPosition = slots;
      });
    } catch (e) {
      _initDemoState(reason: '$e');
    } finally {
      setState(() {
        _loading = false;
      });
    }
  }

  void _initDemoState({required String reason}) {
    final now = DateTime.now();
    final daysAhead = (DateTime.sunday - now.weekday + 7) % 7;
    final sunday = now.add(Duration(days: daysAhead));

    final demoUsers = <CloudUser>[
      CloudUser(userId: 101, role: 'media', isActive: true, fullName: 'Андрей'),
      CloudUser(userId: 102, role: 'media', isActive: true, fullName: 'Богдан'),
      CloudUser(userId: 103, role: 'media', isActive: true, fullName: 'Виктор'),
      CloudUser(userId: 104, role: 'media', isActive: true, fullName: 'Глеб'),
      CloudUser(userId: 105, role: 'media', isActive: true, fullName: 'Денис'),
      CloudUser(
          userId: 106, role: 'media', isActive: true, fullName: 'Евгений'),
      CloudUser(userId: 107, role: 'media', isActive: true, fullName: 'Жан'),
      CloudUser(userId: 108, role: 'sound', isActive: true, fullName: 'Захар'),
    ];

    final slots = <String, RotationSlot>{
      _positions[0]:
          RotationSlot(position: _positions[0], userId: 101, holdRemaining: 2),
      _positions[1]: RotationSlot(
        position: _positions[1],
        userId: 102,
        partnerUserId: 106,
        primaryPart: _partWorship,
        partnerPart: _partSermon,
      ),
      _positions[2]: RotationSlot(position: _positions[2], userId: 103),
      _positions[3]: RotationSlot(position: _positions[3], userId: 104),
      _positions[4]: RotationSlot(position: _positions[4], userId: 105),
      _positions[5]: RotationSlot(position: _positions[5], userId: 107),
    };

    setState(() {
      _demoMode = true;
      _error = 'Нет связи с сервером, включён демо-режим. Детали: $reason';
      _weekId = 'DEMO';
      _targetDateIso =
          '${sunday.year.toString().padLeft(4, '0')}-${sunday.month.toString().padLeft(2, '0')}-${sunday.day.toString().padLeft(2, '0')}';
      _users = demoUsers;
      _slotByPosition = slots;
    });
  }

  RotationSlot _updatedSlot(
    RotationSlot current, {
    Object? userId = _keep,
    Object? partnerUserId = _keep,
    Object? holdRemaining = _keep,
    Object? primaryPart = _keep,
    Object? partnerPart = _keep,
  }) {
    return RotationSlot(
      position: current.position,
      userId: identical(userId, _keep) ? current.userId : userId as int?,
      partnerUserId: identical(partnerUserId, _keep)
          ? current.partnerUserId
          : partnerUserId as int?,
      holdRemaining: identical(holdRemaining, _keep)
          ? current.holdRemaining
          : holdRemaining as int?,
      primaryPart: identical(primaryPart, _keep)
          ? current.primaryPart
          : primaryPart as String?,
      partnerPart: identical(partnerPart, _keep)
          ? current.partnerPart
          : partnerPart as String?,
    );
  }

  void _setSlot(String position, RotationSlot slot) {
    setState(() {
      _slotByPosition = <String, RotationSlot>{
        ..._slotByPosition,
        position: slot,
      };
    });
  }

  void _showInfo(String text) {
    if (!mounted) {
      return;
    }
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(text)));
  }

  RotationSlot _slotFor(String position) {
    return _slotByPosition[position] ?? RotationSlot(position: position);
  }

  String _userName(int? userId) {
    if (userId == null) {
      return 'Не назначен';
    }
    for (final user in _users) {
      if (user.userId == userId) {
        return user.label;
      }
    }
    return 'ID $userId';
  }

  String _partLabel(String? value) {
    switch (value) {
      case _partWorship:
        return 'Прославление';
      case _partSermon:
        return 'Проповедь';
      default:
        return 'Не указано';
    }
  }

  String _roleLabel(String role) {
    switch (role) {
      case 'admin':
        return 'админ';
      case 'media':
        return 'медиа';
      case 'sound':
        return 'звук';
      default:
        return role;
    }
  }

  Future<CloudUser?> _pickUser({
    required String title,
    int? disallowUserId,
  }) async {
    final source =
        _eligibleUsers.where((u) => u.userId != disallowUserId).toList();
    if (source.isEmpty) {
      return null;
    }

    return showModalBottomSheet<CloudUser>(
      context: context,
      showDragHandle: true,
      isScrollControlled: true,
      builder: (ctx) {
        String query = '';
        final controller = TextEditingController();

        return StatefulBuilder(
          builder: (ctx, setModalState) {
            final list = source
                .where((u) =>
                    u.label.toLowerCase().contains(query.toLowerCase()) ||
                    '${u.userId}'.contains(query))
                .toList();

            return SafeArea(
              child: Padding(
                padding: const EdgeInsets.fromLTRB(16, 8, 16, 16),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Align(
                      alignment: Alignment.centerLeft,
                      child: Text(title,
                          style: Theme.of(context).textTheme.titleLarge),
                    ),
                    const SizedBox(height: 12),
                    TextField(
                      controller: controller,
                      decoration: const InputDecoration(
                        hintText: 'Поиск по имени или ID',
                        prefixIcon: Icon(Icons.search),
                      ),
                      onChanged: (value) {
                        setModalState(() {
                          query = value.trim();
                        });
                      },
                    ),
                    const SizedBox(height: 12),
                    Flexible(
                      child: ListView.separated(
                        shrinkWrap: true,
                        itemCount: list.length,
                        separatorBuilder: (_, __) => const Divider(height: 1),
                        itemBuilder: (_, index) {
                          final user = list[index];
                          return ListTile(
                            dense: true,
                            title: Text(user.label),
                            subtitle: Text(
                                'ID ${user.userId}  •  роль: ${_roleLabel(user.role)}'),
                            onTap: () => Navigator.of(ctx).pop(user),
                          );
                        },
                      ),
                    ),
                  ],
                ),
              ),
            );
          },
        );
      },
    );
  }

  Future<int?> _askHoldCount({int initial = 3}) async {
    final controller = TextEditingController(text: '$initial');
    return showDialog<int>(
      context: context,
      builder: (ctx) {
        return AlertDialog(
          title: const Text('Фиксация позиции'),
          content: TextField(
            controller: controller,
            keyboardType: TextInputType.number,
            decoration:
                const InputDecoration(hintText: 'Количество служений (1..52)'),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.of(ctx).pop(),
              child: const Text('Отмена'),
            ),
            FilledButton(
              onPressed: () {
                final value = int.tryParse(controller.text.trim());
                if (value == null || value < 1 || value > 52) {
                  return;
                }
                Navigator.of(ctx).pop(value);
              },
              child: const Text('Сохранить'),
            ),
          ],
        );
      },
    );
  }

  Future<void> _runAction(
    Future<void> Function() action, {
    String? successText,
    bool reloadAfter = true,
  }) async {
    if (_actionBusy) {
      return;
    }

    setState(() {
      _actionBusy = true;
    });

    try {
      await action();
      if (!mounted) {
        return;
      }
      if (successText != null && successText.isNotEmpty) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(successText)));
      }
      if (reloadAfter) {
        await _load();
      }
    } catch (e) {
      if (!mounted) {
        return;
      }
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text('Ошибка действия: $e')));
    } finally {
      if (mounted) {
        setState(() {
          _actionBusy = false;
        });
      }
    }
  }

  Future<void> _assignMain(String position, RotationSlot slot) async {
    final picked = await _pickUser(
      title: 'Назначить основного: $position',
      disallowUserId: slot.partnerUserId,
    );
    if (picked == null) {
      return;
    }

    if (_demoMode) {
      await _runAction(() async {
        final current = _slotFor(position);
        final partnerConflicts = current.partnerUserId == picked.userId;
        _setSlot(
          position,
          _updatedSlot(
            current,
            userId: picked.userId,
            holdRemaining:
                current.userId == picked.userId ? current.holdRemaining : null,
            partnerUserId: partnerConflicts ? null : current.partnerUserId,
            primaryPart: partnerConflicts ? null : current.primaryPart,
            partnerPart: partnerConflicts ? null : current.partnerPart,
          ),
        );
      }, successText: 'Основной назначен', reloadAfter: false);
      return;
    }

    await _runAction(
      () async {
        await widget.apiClient.setRotationSlot(
          weekId: _weekId,
          position: position,
          userId: picked.userId,
        );
        if (slot.partnerUserId == picked.userId) {
          await widget.apiClient
              .clearPartner(weekId: _weekId, position: position);
        }
      },
      successText: 'Основной назначен',
    );
  }

  Future<void> _clearMain(String position) async {
    if (_demoMode) {
      await _runAction(() async {
        final current = _slotFor(position);
        _setSlot(
          position,
          _updatedSlot(
            current,
            userId: null,
            holdRemaining: null,
            partnerUserId: null,
            primaryPart: null,
            partnerPart: null,
          ),
        );
      }, successText: 'Основной очищен', reloadAfter: false);
      return;
    }

    await _runAction(
      () async {
        await widget.apiClient
            .clearRotationSlot(weekId: _weekId, position: position);
        await widget.apiClient.clearHold(position: position);
      },
      successText: 'Основной очищен',
    );
  }

  Future<void> _assignPartner(String position, RotationSlot slot) async {
    final picked = await _pickUser(
      title: 'Назначить напарника: $position',
      disallowUserId: slot.userId,
    );
    if (picked == null) {
      return;
    }

    if (_demoMode) {
      await _runAction(() async {
        final current = _slotFor(position);
        if (current.userId == picked.userId) {
          _showInfo('Основной и напарник не могут быть одним человеком.');
          return;
        }
        _setSlot(
          position,
          _updatedSlot(
            current,
            partnerUserId: picked.userId,
            primaryPart: current.primaryPart ?? _partWorship,
            partnerPart: current.partnerPart ?? _partSermon,
          ),
        );
      }, successText: 'Напарник назначен', reloadAfter: false);
      return;
    }

    await _runAction(
      () async {
        await widget.apiClient.setPartner(
          weekId: _weekId,
          position: position,
          userId: picked.userId,
        );
      },
      successText: 'Напарник назначен',
    );
  }

  Future<void> _clearPartner(String position) async {
    if (_demoMode) {
      await _runAction(() async {
        final current = _slotFor(position);
        _setSlot(
          position,
          _updatedSlot(
            current,
            partnerUserId: null,
            primaryPart: null,
            partnerPart: null,
          ),
        );
      }, successText: 'Напарник удалён', reloadAfter: false);
      return;
    }

    await _runAction(
      () async {
        await widget.apiClient
            .clearPartner(weekId: _weekId, position: position);
      },
      successText: 'Напарник удалён',
    );
  }

  Future<void> _setHold(String position, RotationSlot slot) async {
    final mainUserId = slot.userId;
    if (mainUserId == null) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
            content: Text('Сначала назначьте основного, потом фиксацию.')),
      );
      return;
    }

    final value = await _askHoldCount(initial: slot.holdRemaining ?? 3);
    if (value == null) {
      return;
    }

    if (_demoMode) {
      await _runAction(() async {
        final current = _slotFor(position);
        _setSlot(position, _updatedSlot(current, holdRemaining: value));
      }, successText: 'Фиксация обновлена', reloadAfter: false);
      return;
    }

    await _runAction(
      () async {
        await widget.apiClient.setHold(
          position: position,
          userId: mainUserId,
          remaining: value,
        );
      },
      successText: 'Фиксация обновлена',
    );
  }

  Future<void> _clearHold(String position) async {
    if (_demoMode) {
      await _runAction(() async {
        final current = _slotFor(position);
        _setSlot(position, _updatedSlot(current, holdRemaining: null));
      }, successText: 'Фиксация снята', reloadAfter: false);
      return;
    }

    await _runAction(
      () async {
        await widget.apiClient.clearHold(position: position);
      },
      successText: 'Фиксация снята',
    );
  }

  Future<void> _generateRotation() async {
    if (_demoMode) {
      await _runAction(() async {
        final ids = _eligibleUsers.map((u) => u.userId).toList();
        if (ids.isEmpty) {
          _showInfo('Нет активных служителей для ротации.');
          return;
        }

        final shift = DateTime.now().millisecond % ids.length;
        final rotated = <int>[
          ...ids.sublist(shift),
          ...ids.sublist(0, shift),
        ];

        final used = <int>{};
        final nextSlots = <String, RotationSlot>{..._slotByPosition};

        for (final position in _positions) {
          final current = _slotFor(position);
          final hasHold =
              (current.holdRemaining ?? 0) > 0 && current.userId != null;
          if (hasHold) {
            used.add(current.userId!);
            nextSlots[position] = current;
            continue;
          }

          final candidate = rotated.firstWhere(
            (id) => !used.contains(id) && id != current.partnerUserId,
            orElse: () => rotated.first,
          );
          used.add(candidate);
          final partnerConflicts = current.partnerUserId == candidate;
          nextSlots[position] = _updatedSlot(
            current,
            userId: candidate,
            holdRemaining: null,
            partnerUserId: partnerConflicts ? null : current.partnerUserId,
            primaryPart: partnerConflicts ? null : current.primaryPart,
            partnerPart: partnerConflicts ? null : current.partnerPart,
          );
        }

        setState(() {
          _slotByPosition = nextSlots;
        });
      }, successText: 'Ротация сгенерирована', reloadAfter: false);
      return;
    }

    await _runAction(
      () async {
        await widget.apiClient.generateRotation(_weekId);
      },
      successText: 'Ротация сгенерирована',
    );
  }

  Future<void> _setPartnerParts(String position, RotationSlot slot) async {
    if (slot.partnerUserId == null) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Сначала назначьте напарника.')),
      );
      return;
    }

    final mode = await showModalBottomSheet<String>(
      context: context,
      showDragHandle: true,
      builder: (ctx) {
        return SafeArea(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              ListTile(
                title:
                    const Text('Основной: Прославление / Напарник: Проповедь'),
                onTap: () => Navigator.of(ctx).pop('wp'),
              ),
              ListTile(
                title:
                    const Text('Основной: Проповедь / Напарник: Прославление'),
                onTap: () => Navigator.of(ctx).pop('pw'),
              ),
              ListTile(
                title: const Text('Без распределения частей'),
                onTap: () => Navigator.of(ctx).pop('none'),
              ),
            ],
          ),
        );
      },
    );

    if (mode == null) {
      return;
    }

    String? primaryPart;
    String? partnerPart;
    if (mode == 'wp') {
      primaryPart = _partWorship;
      partnerPart = _partSermon;
    } else if (mode == 'pw') {
      primaryPart = _partSermon;
      partnerPart = _partWorship;
    }

    if (_demoMode) {
      await _runAction(() async {
        final current = _slotFor(position);
        _setSlot(
          position,
          _updatedSlot(
            current,
            primaryPart: primaryPart,
            partnerPart: partnerPart,
          ),
        );
      }, successText: 'Части служения обновлены', reloadAfter: false);
      return;
    }

    await _runAction(
      () async {
        await widget.apiClient.setPartnerParts(
          weekId: _weekId,
          position: position,
          primaryPart: primaryPart,
          partnerPart: partnerPart,
        );
      },
      successText: 'Части служения обновлены',
    );
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final color = theme.colorScheme;
    final isDark = theme.brightness == Brightness.dark;
    final assignedCount =
        _positions.where((p) => _slotFor(p).userId != null).length;
    final fixedCount =
        _positions.where((p) => (_slotFor(p).holdRemaining ?? 0) > 0).length;
    final visiblePositions = _visiblePositions;
    final headerStart = isDark
        ? Color.alphaBlend(
            color.primary.withValues(alpha: 0.18),
            const Color(0xFF23252D),
          )
        : color.primary.withValues(alpha: 0.95);
    final headerEnd = isDark
        ? Color.alphaBlend(
            color.secondary.withValues(alpha: 0.24),
            const Color(0xFF2A222A),
          )
        : color.secondary.withValues(alpha: 0.75);

    if (_loading) {
      return const Center(child: CircularProgressIndicator());
    }

    if (_error != null && !_demoMode) {
      return Center(
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Text('Не удалось загрузить ротацию\n$_error',
                  textAlign: TextAlign.center),
              const SizedBox(height: 12),
              FilledButton(onPressed: _load, child: const Text('Повторить')),
            ],
          ),
        ),
      );
    }

    return RefreshIndicator(
      onRefresh: _load,
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Container(
            padding: const EdgeInsets.all(16),
            decoration: BoxDecoration(
              borderRadius: BorderRadius.circular(26),
              gradient: LinearGradient(
                colors: [
                  headerStart,
                  headerEnd,
                ],
                begin: Alignment.topLeft,
                end: Alignment.bottomRight,
              ),
              boxShadow: [
                BoxShadow(
                  color: isDark
                      ? const Color(0x30000000)
                      : color.primary.withValues(alpha: 0.24),
                  blurRadius: 20,
                  offset: const Offset(0, 8),
                ),
              ],
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Container(
                      width: 42,
                      height: 42,
                      decoration: BoxDecoration(
                        color: Colors.white
                            .withValues(alpha: isDark ? 0.18 : 0.24),
                        borderRadius: BorderRadius.circular(14),
                      ),
                      child: const Icon(Icons.event_note, color: Colors.white),
                    ),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            'Ближайшая неделя: $_weekId',
                            style: theme.textTheme.titleLarge
                                ?.copyWith(color: Colors.white),
                          ),
                          const SizedBox(height: 4),
                          Text(
                            'Воскресенье: $_targetDateIso',
                            style: const TextStyle(color: Colors.white),
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 12),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    _StatBadge(label: 'Назначено', value: '$assignedCount/6'),
                    _StatBadge(label: 'Фиксации', value: '$fixedCount'),
                    _StatBadge(
                        label: 'Режим', value: _demoMode ? 'Демо' : 'Live'),
                  ],
                ),
                const SizedBox(height: 12),
                Wrap(
                  spacing: 10,
                  runSpacing: 10,
                  children: [
                    _HeaderActionButton(
                      icon: Icons.auto_fix_high,
                      label: 'Сгенерировать',
                      onTap: _actionBusy ? null : _generateRotation,
                    ),
                    _HeaderActionButton(
                      icon: Icons.refresh,
                      label: 'Обновить',
                      onTap: _actionBusy ? null : _load,
                    ),
                  ],
                ),
                if (_demoMode) ...[
                  const SizedBox(height: 8),
                  const Text(
                    'Демо-режим: локальные изменения без сервера',
                    style: TextStyle(color: Colors.white),
                  ),
                ],
              ],
            ),
          ),
          if (_demoMode) ...[
            Card(
              color: isDark ? const Color(0xFF2A2323) : const Color(0xFFFFF4D9),
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Row(
                  children: [
                    Icon(
                      Icons.info_outline,
                      color: isDark
                          ? const Color(0xFFFFD4D4)
                          : const Color(0xFF664C2A),
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text(
                        'Нет связи с сервером. Доступен демо-режим: все кнопки работают локально.',
                        style: TextStyle(
                          color: isDark
                              ? const Color(0xFFFFE6E6)
                              : const Color(0xFF5B4630),
                          fontWeight: FontWeight.w600,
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
              padding: const EdgeInsets.all(12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('Навигация ротации', style: theme.textTheme.titleMedium),
                  const SizedBox(height: 8),
                  SingleChildScrollView(
                    scrollDirection: Axis.horizontal,
                    child: Row(
                      children: [
                        ChoiceChip(
                          label: const Text('Все позиции'),
                          selected: _positionFilter == null,
                          onSelected: (_) {
                            setState(() {
                              _positionFilter = null;
                            });
                          },
                        ),
                        const SizedBox(width: 8),
                        for (final position in _positions) ...[
                          ChoiceChip(
                            label: Text(position),
                            selected: _positionFilter == position,
                            onSelected: (_) => _openOnlyPosition(position),
                          ),
                          const SizedBox(width: 8),
                        ],
                      ],
                    ),
                  ),
                  const SizedBox(height: 8),
                  SwitchListTile(
                    dense: true,
                    contentPadding: EdgeInsets.zero,
                    title: const Text('Только без назначенного основного'),
                    value: _onlyUnassigned,
                    onChanged: (value) {
                      setState(() {
                        _onlyUnassigned = value;
                      });
                    },
                  ),
                  if (_positionFilter != null) ...[
                    const SizedBox(height: 8),
                    Row(
                      children: [
                        OutlinedButton.icon(
                          onPressed: () => _selectPrevNext(false),
                          icon: const Icon(Icons.chevron_left),
                          label: const Text('Пред.'),
                        ),
                        const SizedBox(width: 8),
                        OutlinedButton.icon(
                          onPressed: () => _selectPrevNext(true),
                          icon: const Icon(Icons.chevron_right),
                          label: const Text('След.'),
                        ),
                        const Spacer(),
                        TextButton(
                          onPressed: () {
                            setState(() {
                              _positionFilter = null;
                            });
                          },
                          child: const Text('Сбросить фильтр'),
                        ),
                      ],
                    ),
                  ],
                ],
              ),
            ),
          ),
          const SizedBox(height: 12),
          if (visiblePositions.isEmpty)
            Card(
              child: Padding(
                padding: const EdgeInsets.all(14),
                child: Text(
                  _onlyUnassigned
                      ? 'Все позиции уже назначены. Выключите фильтр, чтобы увидеть весь список.'
                      : 'Нет данных для отображения по выбранному фильтру.',
                ),
              ),
            ),
          for (final position in visiblePositions) ...[
            _RotationCard(
              position: position,
              slot: _slotFor(position),
              actionBusy: _actionBusy,
              mainLabel: _userName(_slotFor(position).userId),
              partnerLabel: _userName(_slotFor(position).partnerUserId),
              primaryPartLabel: _partLabel(_slotFor(position).primaryPart),
              partnerPartLabel: _partLabel(_slotFor(position).partnerPart),
              isExpanded: _expandedPositions.contains(position),
              onExpandedChanged: (expanded) {
                setState(() {
                  if (expanded) {
                    _expandedPositions.add(position);
                  } else {
                    _expandedPositions.remove(position);
                  }
                });
              },
              onAssignMain: () => _assignMain(position, _slotFor(position)),
              onClearMain: () => _clearMain(position),
              onAssignPartner: () =>
                  _assignPartner(position, _slotFor(position)),
              onClearPartner: () => _clearPartner(position),
              onSetHold: () => _setHold(position, _slotFor(position)),
              onClearHold: () => _clearHold(position),
              onSetPartnerParts: () =>
                  _setPartnerParts(position, _slotFor(position)),
            ),
            const SizedBox(height: 12),
          ],
        ],
      ),
    );
  }
}

class _RotationCard extends StatelessWidget {
  const _RotationCard({
    required this.position,
    required this.slot,
    required this.actionBusy,
    required this.mainLabel,
    required this.partnerLabel,
    required this.primaryPartLabel,
    required this.partnerPartLabel,
    required this.isExpanded,
    required this.onExpandedChanged,
    required this.onAssignMain,
    required this.onClearMain,
    required this.onAssignPartner,
    required this.onClearPartner,
    required this.onSetHold,
    required this.onClearHold,
    required this.onSetPartnerParts,
  });

  final String position;
  final RotationSlot slot;
  final bool actionBusy;
  final String mainLabel;
  final String partnerLabel;
  final String primaryPartLabel;
  final String partnerPartLabel;
  final bool isExpanded;
  final ValueChanged<bool> onExpandedChanged;
  final VoidCallback onAssignMain;
  final VoidCallback onClearMain;
  final VoidCallback onAssignPartner;
  final VoidCallback onClearPartner;
  final VoidCallback onSetHold;
  final VoidCallback onClearHold;
  final VoidCallback onSetPartnerParts;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final color = theme.colorScheme;
    final isDark = theme.brightness == Brightness.dark;
    final hold = slot.holdRemaining;
    final holdBg = isDark
        ? color.primary.withValues(alpha: 0.28)
        : color.primary.withValues(alpha: 0.14);
    final holdFg = isDark ? Colors.white : color.primary;
    final shouldExpand = isExpanded || hold != null || slot.userId == null;
    final summaryStyle = TextStyle(
      color: theme.textTheme.bodyMedium?.color?.withValues(alpha: 0.9),
      fontWeight: FontWeight.w600,
    );
    return Card(
      child: Theme(
        data: theme.copyWith(dividerColor: Colors.transparent),
        child: ExpansionTile(
          key: PageStorageKey<String>('rotation-$position'),
          initiallyExpanded: shouldExpand,
          onExpansionChanged: onExpandedChanged,
          tilePadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 6),
          childrenPadding: const EdgeInsets.fromLTRB(14, 0, 14, 14),
          leading: Container(
            width: 7,
            height: 28,
            decoration: BoxDecoration(
              borderRadius: BorderRadius.circular(10),
              color: color.primary.withValues(alpha: isDark ? 0.9 : 0.75),
            ),
          ),
          title: Text(position, style: theme.textTheme.titleLarge),
          subtitle: Padding(
            padding: const EdgeInsets.only(top: 6),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('Основной: $mainLabel', style: summaryStyle),
                const SizedBox(height: 2),
                Text('Напарник: $partnerLabel', style: summaryStyle),
                if (slot.partnerUserId != null) ...[
                  const SizedBox(height: 2),
                  Text(
                    'Части: $primaryPartLabel / $partnerPartLabel',
                    style: summaryStyle.copyWith(fontWeight: FontWeight.w500),
                  ),
                ],
              ],
            ),
          ),
          trailing: (hold != null && hold > 0)
              ? Chip(
                  backgroundColor: holdBg,
                  side: BorderSide(color: holdFg.withValues(alpha: 0.35)),
                  label: Text(
                    'Фиксация: $hold',
                    style: TextStyle(
                      color: holdFg,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                  avatar: Icon(Icons.push_pin, size: 16, color: holdFg),
                )
              : Icon(shouldExpand ? Icons.expand_less : Icons.expand_more),
          children: [
            _RoleLine(
              icon: Icons.person,
              label: 'Основной',
              value: mainLabel,
            ),
            const SizedBox(height: 6),
            _RoleLine(
              icon: Icons.people_alt_outlined,
              label: 'Напарник',
              value: partnerLabel,
            ),
            if (slot.partnerUserId != null) ...[
              const SizedBox(height: 6),
              Text(
                  'Части: основной — $primaryPartLabel, напарник — $partnerPartLabel'),
            ],
            const SizedBox(height: 12),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                _ActionMiniButton(
                  onPressed: actionBusy ? null : onAssignMain,
                  icon: Icons.person_add_alt_1,
                  label: 'Осн. +',
                ),
                _ActionMiniButton(
                  onPressed: actionBusy ? null : onClearMain,
                  icon: Icons.person_off_outlined,
                  label: 'Осн. очистить',
                  outlined: true,
                ),
                _ActionMiniButton(
                  onPressed: actionBusy ? null : onAssignPartner,
                  icon: Icons.group_add,
                  label: 'Нап. +',
                  tonal: true,
                ),
                _ActionMiniButton(
                  onPressed: actionBusy ? null : onClearPartner,
                  icon: Icons.group_off_outlined,
                  label: 'Нап. удалить',
                  outlined: true,
                ),
                _ActionMiniButton(
                  onPressed: actionBusy ? null : onSetPartnerParts,
                  icon: Icons.tune,
                  label: 'Части',
                  tonal: true,
                ),
                _ActionMiniButton(
                  onPressed: actionBusy ? null : onSetHold,
                  icon: Icons.push_pin_outlined,
                  label: 'Фиксировать',
                  tonal: true,
                ),
                _ActionMiniButton(
                  onPressed: actionBusy ? null : onClearHold,
                  icon: Icons.lock_reset_rounded,
                  label: 'Снять фикс.',
                  outlined: true,
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class _RoleLine extends StatelessWidget {
  const _RoleLine({
    required this.icon,
    required this.label,
    required this.value,
  });

  final IconData icon;
  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    final color = Theme.of(context).colorScheme;
    return Row(
      children: [
        Icon(icon, size: 16, color: color.primary),
        const SizedBox(width: 6),
        Text('$label: ', style: const TextStyle(fontWeight: FontWeight.w600)),
        Expanded(child: Text(value)),
      ],
    );
  }
}

class _ActionMiniButton extends StatelessWidget {
  const _ActionMiniButton({
    required this.onPressed,
    required this.icon,
    required this.label,
    this.tonal = false,
    this.outlined = false,
  });

  final VoidCallback? onPressed;
  final IconData icon;
  final String label;
  final bool tonal;
  final bool outlined;

  @override
  Widget build(BuildContext context) {
    final color = Theme.of(context).colorScheme;
    final buttonChild = Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Icon(icon, size: 16),
        const SizedBox(width: 5),
        Text(label),
      ],
    );

    if (outlined) {
      return OutlinedButton(
        onPressed: onPressed,
        child: buttonChild,
      );
    }
    if (tonal) {
      return FilledButton.tonal(
        onPressed: onPressed,
        style: FilledButton.styleFrom(
          backgroundColor: color.primary.withValues(alpha: 0.14),
          foregroundColor: color.primary,
        ),
        child: buttonChild,
      );
    }
    return FilledButton(
      onPressed: onPressed,
      child: buttonChild,
    );
  }
}

class _HeaderActionButton extends StatelessWidget {
  const _HeaderActionButton({
    required this.icon,
    required this.label,
    required this.onTap,
  });

  final IconData icon;
  final String label;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    return InkWell(
      onTap: onTap,
      borderRadius: BorderRadius.circular(16),
      child: Ink(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
        decoration: BoxDecoration(
          color: Colors.white.withValues(alpha: 0.2),
          borderRadius: BorderRadius.circular(16),
          border: Border.all(color: Colors.white.withValues(alpha: 0.28)),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(icon, color: Colors.white, size: 18),
            const SizedBox(width: 6),
            Text(label, style: const TextStyle(color: Colors.white)),
          ],
        ),
      ),
    );
  }
}

class _StatBadge extends StatelessWidget {
  const _StatBadge({
    required this.label,
    required this.value,
  });

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
      decoration: BoxDecoration(
        color: Colors.white.withValues(alpha: 0.2),
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: Colors.white.withValues(alpha: 0.3)),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Text('$label: ', style: const TextStyle(color: Colors.white)),
          Text(
            value,
            style: const TextStyle(
              color: Colors.white,
              fontWeight: FontWeight.w700,
            ),
          ),
        ],
      ),
    );
  }
}
