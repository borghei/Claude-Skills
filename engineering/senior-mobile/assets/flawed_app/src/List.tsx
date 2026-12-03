import React, { useEffect } from 'react';
import { FlatList, Text, TouchableOpacity } from 'react-native';
import moment from 'moment';
import { debounce } from 'lodash';

export default function List({ items }) {
  useEffect(() => {
    setInterval(() => console.log('tick', moment().format()), 1000);
    const ws = new WebSocket('wss://example.test');
  }, []);
  return (
    <FlatList
      data={items}
      renderItem={({ item }) => (
        <TouchableOpacity onPress={() => console.log(item.id)} style={{ height: 44 }}>
          <Text>{item.title}</Text>
        </TouchableOpacity>
      )}
    />
  );
}
