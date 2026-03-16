import 'dart:convert';

import 'package:http/http.dart' as http;

class CloudUser {
  CloudUser({
    required this.userId,
    required this.role,
    required this.isActive,
    this.username,
    this.fullName,
  });

  final int userId;
  final String role;
  final bool isActive;
  final String? username;
  final String? fullName;

  String get label => (fullName?.isNotEmpty == true
      ? fullName!
      : (username?.isNotEmpty == true ? username! : '$userId'));

  factory CloudUser.fromJson(Map<String, dynamic> json) {
    return CloudUser(
      userId: json['user_id'] as int,
      role: (json['role'] ?? 'media') as String,
      isActive: (json['is_active'] ?? true) as bool,
      username: json['username'] as String?,
      fullName: json['full_name'] as String?,
    );
  }
}

class AuthUser {
  AuthUser({
    required this.userId,
    required this.login,
    required this.role,
    required this.isActive,
    this.username,
    this.fullName,
  });

  final int userId;
  final String login;
  final String role;
  final bool isActive;
  final String? username;
  final String? fullName;

  String get label =>
      (fullName?.isNotEmpty == true ? fullName! : (username?.isNotEmpty == true ? username! : login));

  factory AuthUser.fromJson(Map<String, dynamic> json) {
    return AuthUser(
      userId: json['user_id'] as int,
      login: json['login'] as String,
      role: (json['role'] ?? 'media') as String,
      isActive: (json['is_active'] ?? true) as bool,
      username: json['username'] as String?,
      fullName: json['full_name'] as String?,
    );
  }
}

class AuthLoginResult {
  AuthLoginResult({
    required this.token,
    required this.user,
  });

  final String token;
  final AuthUser user;

  factory AuthLoginResult.fromJson(Map<String, dynamic> json) {
    return AuthLoginResult(
      token: json['token'] as String,
      user: AuthUser.fromJson(json['user'] as Map<String, dynamic>),
    );
  }
}

class UpcomingWeek {
  UpcomingWeek({required this.weekId, required this.targetDateIso});

  final String weekId;
  final String targetDateIso;

  factory UpcomingWeek.fromJson(Map<String, dynamic> json) {
    return UpcomingWeek(
      weekId: json['week_id'] as String,
      targetDateIso: json['target_date_iso'] as String,
    );
  }
}

class RotationSlot {
  RotationSlot({
    required this.position,
    this.userId,
    this.partnerUserId,
    this.holdRemaining,
    this.primaryPart,
    this.partnerPart,
  });

  final String position;
  final int? userId;
  final int? partnerUserId;
  final int? holdRemaining;
  final String? primaryPart;
  final String? partnerPart;

  factory RotationSlot.fromJson(Map<String, dynamic> json) {
    return RotationSlot(
      position: json['position'] as String,
      userId: json['user_id'] as int?,
      partnerUserId: json['partner_user_id'] as int?,
      holdRemaining: json['hold_remaining'] as int?,
      primaryPart: json['primary_part'] as String?,
      partnerPart: json['partner_part'] as String?,
    );
  }
}

class RotationWeek {
  RotationWeek({required this.weekId, required this.slots});

  final String weekId;
  final List<RotationSlot> slots;

  factory RotationWeek.fromJson(Map<String, dynamic> json) {
    final list =
        (json['slots'] as List<dynamic>? ?? []).cast<Map<String, dynamic>>();
    return RotationWeek(
      weekId: json['week_id'] as String,
      slots: list.map(RotationSlot.fromJson).toList(),
    );
  }
}

class ApiClient {
  ApiClient(
      {required this.baseUrl,
      required this.apiKey,
      required this.actingUserId,
      this.authToken = ''});

  String baseUrl;
  String apiKey;
  int actingUserId;
  String authToken;

  void updateConfig({
    String? baseUrl,
    String? apiKey,
    int? actingUserId,
    String? authToken,
  }) {
    if (baseUrl != null) {
      this.baseUrl = baseUrl.trim().endsWith('/')
          ? baseUrl.trim().substring(0, baseUrl.trim().length - 1)
          : baseUrl.trim();
    }
    if (apiKey != null) {
      this.apiKey = apiKey.trim();
    }
    if (actingUserId != null) {
      this.actingUserId = actingUserId;
    }
    if (authToken != null) {
      this.authToken = authToken.trim();
    }
  }

  Map<String, String> get _headers => {
        'Content-Type': 'application/json',
        if (apiKey.isNotEmpty) 'x-api-key': apiKey,
        if (authToken.isNotEmpty) 'Authorization': 'Bearer $authToken',
      };

  Uri _uri(String path) {
    final normalized = baseUrl.trim().endsWith('/')
        ? baseUrl.trim().substring(0, baseUrl.trim().length - 1)
        : baseUrl.trim();
    if (normalized.isEmpty) {
      throw Exception('Не указан адрес сервера');
    }
    return Uri.parse('$normalized$path');
  }

  Future<Map<String, dynamic>> getHealth() async {
    final response = await http.get(_uri('/v1/health'), headers: _headers);
    if (response.statusCode >= 400) {
      throw Exception('Health request failed: ${response.statusCode}');
    }
    return jsonDecode(response.body) as Map<String, dynamic>;
  }

  Future<List<dynamic>> getUsers() async {
    final response = await http.get(_uri('/v1/users'), headers: _headers);
    if (response.statusCode >= 400) {
      throw Exception('Users request failed: ${response.statusCode}');
    }
    final payload = jsonDecode(response.body) as List<dynamic>;
    return payload;
  }

  Future<List<CloudUser>> getUsersTyped() async {
    final payload = await getUsers();
    return payload
        .map((e) => CloudUser.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<UpcomingWeek> getUpcomingWeek() async {
    final response =
        await http.get(_uri('/v1/weeks/upcoming'), headers: _headers);
    if (response.statusCode >= 400) {
      throw Exception('Upcoming week request failed: ${response.statusCode}');
    }
    return UpcomingWeek.fromJson(
        jsonDecode(response.body) as Map<String, dynamic>);
  }

  Future<RotationWeek> getRotation(String weekId) async {
    final response =
        await http.get(_uri('/v1/rotations/$weekId'), headers: _headers);
    if (response.statusCode >= 400) {
      throw Exception('Rotation request failed: ${response.statusCode}');
    }
    return RotationWeek.fromJson(
        jsonDecode(response.body) as Map<String, dynamic>);
  }

  Future<AuthLoginResult> login({
    required String login,
    required String password,
  }) async {
    final response = await http.post(
      _uri('/v1/auth/login'),
      headers: _headers,
      body: jsonEncode({
        'login': login.trim(),
        'password': password,
      }),
    );
    if (response.statusCode >= 400) {
      throw Exception('Login failed: ${response.statusCode}');
    }
    return AuthLoginResult.fromJson(jsonDecode(response.body) as Map<String, dynamic>);
  }

  Future<AuthUser> me() async {
    final response = await http.get(_uri('/v1/auth/me'), headers: _headers);
    if (response.statusCode >= 400) {
      throw Exception('Me request failed: ${response.statusCode}');
    }
    return AuthUser.fromJson(jsonDecode(response.body) as Map<String, dynamic>);
  }

  Future<void> logout() async {
    final response = await http.post(_uri('/v1/auth/logout'), headers: _headers);
    if (response.statusCode >= 400) {
      throw Exception('Logout failed: ${response.statusCode}');
    }
  }

  Future<List<AuthUser>> getManagedUsers() async {
    final response = await http.get(_uri('/v1/admin/users'), headers: _headers);
    if (response.statusCode >= 400) {
      throw Exception('Managed users request failed: ${response.statusCode}');
    }
    final payload = jsonDecode(response.body) as List<dynamic>;
    return payload
        .map((e) => AuthUser.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<AuthUser> createManagedUser({
    required String login,
    required String password,
    required String role,
    String? fullName,
    String? username,
    bool isActive = true,
    int? userId,
  }) async {
    final response = await http.post(
      _uri('/v1/admin/users'),
      headers: _headers,
      body: jsonEncode({
        'login': login.trim(),
        'password': password,
        'role': role,
        'full_name': fullName,
        'username': username,
        'is_active': isActive,
        'user_id': userId,
      }),
    );
    if (response.statusCode >= 400) {
      throw Exception('Create user failed: ${response.statusCode}');
    }
    return AuthUser.fromJson(jsonDecode(response.body) as Map<String, dynamic>);
  }

  Future<AuthUser> updateManagedUser({
    required int userId,
    String? login,
    String? password,
    String? role,
    String? fullName,
    String? username,
    bool? isActive,
  }) async {
    final response = await http.patch(
      _uri('/v1/admin/users/$userId'),
      headers: _headers,
      body: jsonEncode({
        'login': login,
        'password': password,
        'role': role,
        'full_name': fullName,
        'username': username,
        'is_active': isActive,
      }),
    );
    if (response.statusCode >= 400) {
      throw Exception('Update user failed: ${response.statusCode}');
    }
    return AuthUser.fromJson(jsonDecode(response.body) as Map<String, dynamic>);
  }

  Future<RotationWeek> generateRotation(String weekId) async {
    final response = await http.post(
      _uri('/v1/rotations/$weekId/generate?changed_by=$actingUserId'),
      headers: _headers,
    );
    if (response.statusCode >= 400) {
      throw Exception('Generate rotation failed: ${response.statusCode}');
    }
    return RotationWeek.fromJson(
        jsonDecode(response.body) as Map<String, dynamic>);
  }

  Future<void> setRotationSlot({
    required String weekId,
    required String position,
    required int userId,
    int? servingOrder,
  }) async {
    final response = await http.post(
      _uri('/v1/rotations/slot'),
      headers: _headers,
      body: jsonEncode({
        'week_id': weekId,
        'position': position,
        'user_id': userId,
        'serving_order': servingOrder,
        'changed_by': actingUserId,
      }),
    );
    if (response.statusCode >= 400) {
      throw Exception('Set rotation slot failed: ${response.statusCode}');
    }
  }

  Future<void> clearRotationSlot({
    required String weekId,
    required String position,
  }) async {
    final response = await http.delete(
      _uri('/v1/rotations/$weekId/slots/${Uri.encodeComponent(position)}'),
      headers: _headers,
    );
    if (response.statusCode >= 400) {
      throw Exception('Clear rotation slot failed: ${response.statusCode}');
    }
  }

  Future<void> setHold({
    required String position,
    required int userId,
    required int remaining,
  }) async {
    final response = await http.post(
      _uri('/v1/holds'),
      headers: _headers,
      body: jsonEncode({
        'position': position,
        'user_id': userId,
        'remaining': remaining,
        'set_by': actingUserId,
      }),
    );
    if (response.statusCode >= 400) {
      throw Exception('Set hold failed: ${response.statusCode}');
    }
  }

  Future<void> clearHold({required String position}) async {
    final response = await http.delete(
      _uri('/v1/holds/${Uri.encodeComponent(position)}'),
      headers: _headers,
    );
    if (response.statusCode >= 400) {
      throw Exception('Clear hold failed: ${response.statusCode}');
    }
  }

  Future<void> setPartner({
    required String weekId,
    required String position,
    required int userId,
  }) async {
    final response = await http.post(
      _uri('/v1/partners'),
      headers: _headers,
      body: jsonEncode({
        'week_id': weekId,
        'position': position,
        'user_id': userId,
        'set_by': actingUserId,
      }),
    );
    if (response.statusCode >= 400) {
      throw Exception('Set partner failed: ${response.statusCode}');
    }
  }

  Future<void> clearPartner({
    required String weekId,
    required String position,
  }) async {
    final response = await http.delete(
      _uri('/v1/partners/$weekId/${Uri.encodeComponent(position)}'),
      headers: _headers,
    );
    if (response.statusCode >= 400) {
      throw Exception('Clear partner failed: ${response.statusCode}');
    }
  }

  Future<void> setPartnerParts({
    required String weekId,
    required String position,
    String? primaryPart,
    String? partnerPart,
  }) async {
    final response = await http.post(
      _uri('/v1/partners/parts'),
      headers: _headers,
      body: jsonEncode({
        'week_id': weekId,
        'position': position,
        'primary_part': primaryPart,
        'partner_part': partnerPart,
        'set_by': actingUserId,
      }),
    );
    if (response.statusCode >= 400) {
      throw Exception('Set partner parts failed: ${response.statusCode}');
    }
  }
}
