import 'package:flutter_coverage_fixture/sign.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('returns a positive sign for a positive number', () {
    expect(sign(8), 1);
  });
}
