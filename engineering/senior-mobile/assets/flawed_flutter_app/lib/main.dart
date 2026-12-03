import 'package:flutter/material.dart';

class _S extends State<W> {
  final _c = TextEditingController();
  late StreamSubscription _sub;
  Widget build(BuildContext context) {
    print('build');
    return Image.network('https://example.test/a.png');
  }
}
