import React, { useCallback, useEffect } from 'react';
import { FlatList, Text, StyleSheet } from 'react-native';

const Row = React.memo(function Row({ title }: { title: string }) {
  return <Text style={styles.row}>{title}</Text>;
});

export default function List({ items }: { items: { id: number; title: string }[] }) {
  const renderItem = useCallback(({ item }: any) => <Row title={item.title} />, []);
  useEffect(() => {
    const id = setInterval(() => {}, 1000);
    return () => clearInterval(id);
  }, []);
  return (
    <FlatList
      data={items}
      renderItem={renderItem}
      keyExtractor={(item) => String(item.id)}
      getItemLayout={(_, i) => ({ length: 44, offset: 44 * i, index: i })}
      windowSize={5}
    />
  );
}

const styles = StyleSheet.create({ row: { height: 44 } });
