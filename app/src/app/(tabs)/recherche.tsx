// Recherche : catégories, puis résultats ; si rien n'existe, on propose de générer le sujet.
import { router } from 'expo-router';
import { useEffect, useState } from 'react';
import { FlatList, Pressable, TextInput, View } from 'react-native';

import { EpisodeRow } from '@/components/EpisodeCard';
import { Close, Search } from '@/components/icons';
import { Empty, ErrorLine, PrimaryButton, Screen, SectionLabel, Text, Title } from '@/components/ui';
import { useApi, type Card } from '@/lib/api';
import { useCatalog } from '@/lib/catalog';
import { useScreenName } from '@/lib/feedback';
import { C, F, categoryColor } from '@/lib/theme';

export default function SearchScreen() {
  useScreenName('recherche');
  const { call } = useApi();
  const { categories, categoryLabel } = useCatalog();
  const [q, setQ] = useState('');
  const [category, setCategory] = useState<string | null>(null);
  const [results, setResults] = useState<Card[] | null>(null);
  const [canGenerate, setCanGenerate] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!q.trim() && !category) {
      setResults(null);
      return;
    }
    const t = setTimeout(async () => {
      try {
        const params = new URLSearchParams({ q: q.trim(), limit: '40' });
        if (category) params.set('category', category);
        const r = await call<{ results: Card[]; can_generate: boolean }>(`/v1/search?${params}`);
        setResults(r.results);
        setCanGenerate(r.can_generate);
        setError(null);
      } catch (e) {
        setError(e instanceof Error ? e.message : String(e));
      }
    }, 300);
    return () => clearTimeout(t);
  }, [q, category, call]);

  const browsing = results === null;

  return (
    <Screen>
      <View style={{ paddingHorizontal: 16, paddingTop: 8 }}>
        <Title>Recherche</Title>
        <View
          style={{
            height: 52,
            borderRadius: 26,
            backgroundColor: C.card,
            borderWidth: 1,
            borderColor: C.border,
            flexDirection: 'row',
            alignItems: 'center',
            paddingHorizontal: 16,
            gap: 10,
          }}>
          <Search size={20} color={C.muted} />
          <TextInput
            value={q}
            onChangeText={setQ}
            placeholder="Un sujet, une personne, un pays…"
            placeholderTextColor={C.muted}
            accessibilityLabel="Rechercher un podcast"
            returnKeyType="search"
            style={{ flex: 1, color: C.text, fontFamily: F.regular, fontSize: 16 }}
          />
          {q || category ? (
            <Pressable
              onPress={() => {
                setQ('');
                setCategory(null);
              }}
              accessibilityLabel="Effacer"
              hitSlop={10}>
              <Close size={18} color={C.muted} />
            </Pressable>
          ) : null}
        </View>
        {category ? (
          <Text size={13} color={C.muted} style={{ marginTop: 10 }}>
            Catégorie : <Text size={13} weight="semibold" color={categoryColor(category)}>{categoryLabel(category)}</Text>
          </Text>
        ) : null}
        {error ? <ErrorLine message={error} /> : null}
      </View>

      {browsing ? (
        <FlatList
          data={categories}
          key="cats"
          numColumns={2}
          keyExtractor={(c) => c.id}
          ListHeaderComponent={<SectionLabel style={{ marginTop: 18 }}>Catégories</SectionLabel>}
          contentContainerStyle={{ paddingHorizontal: 16, paddingBottom: 24 }}
          columnWrapperStyle={{ gap: 12 }}
          ItemSeparatorComponent={() => <View style={{ height: 12 }} />}
          renderItem={({ item }) => {
            const name = item.label ?? item.name ?? item.id;
            const size = Math.min(40, Math.floor(150 / (0.56 * name.length)));
            return (
              <Pressable
                onPress={() => setCategory(item.id)}
                accessibilityRole="button"
                accessibilityLabel={`${name}, ${item.episodes} épisodes`}
                style={({ pressed }) => ({
                  flex: 1,
                  aspectRatio: 1,
                  borderRadius: 24,
                  borderWidth: 1,
                  borderColor: '#222222',
                  backgroundColor: '#121212',
                  overflow: 'hidden',
                  padding: 14,
                  opacity: pressed ? 0.8 : 1,
                })}>
                <Text size={12} color={C.muted}>
                  {item.episodes} épisode{item.episodes > 1 ? 's' : ''}
                </Text>
                <Text
                  weight="bold"
                  size={size}
                  color={categoryColor(item.id)}
                  numberOfLines={1}
                  style={{ position: 'absolute', left: 12, bottom: -size * 0.18, lineHeight: size * 1.1 }}>
                  {name}
                </Text>
              </Pressable>
            );
          }}
        />
      ) : (
        <FlatList
          data={results}
          key="results"
          keyExtractor={(e) => e.id}
          contentContainerStyle={{ paddingHorizontal: 16, paddingTop: 18, paddingBottom: 24, gap: 16 }}
          ListHeaderComponent={
            <SectionLabel>
              {results.length ? `${results.length} résultat${results.length > 1 ? 's' : ''}` : 'Aucun résultat'}
            </SectionLabel>
          }
          renderItem={({ item }) => <EpisodeRow e={item} />}
          ListEmptyComponent={
            canGenerate ? undefined : <Empty title="Rien trouvé" text="Essaie avec d'autres mots." />
          }
          ListFooterComponent={
            q.trim() ? (
              <View style={{ marginTop: 12, gap: 8 }}>
                {canGenerate ? (
                  <Text color={C.muted} style={{ textAlign: 'center' }}>
                    Personne n'a encore traité ce sujet.
                  </Text>
                ) : null}
                <PrimaryButton
                  label={`Générer « ${q.trim()} »`}
                  onPress={() => router.push({ pathname: '/creer', params: { subject: q.trim() } })}
                />
              </View>
            ) : undefined
          }
        />
      )}
    </Screen>
  );
}
