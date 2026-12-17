// Recherche : catégories, puis résultats ; si rien n'existe, on propose de générer le sujet.
import { router } from 'expo-router';
import { useEffect, useState } from 'react';
import { FlatList, Image, TextInput, View, useWindowDimensions } from 'react-native';

import { CategoryArt } from '@/components/CategoryArt';
import { EpisodeRow } from '@/components/EpisodeCard';
import { Close, Search } from '@/components/icons';
import { Empty, ErrorLine, PrimaryButton, Screen, SectionLabel, Text, Title } from '@/components/ui';
import { useApi, type Card } from '@/lib/api';
import { useCatalog } from '@/lib/catalog';
import { useScreenName } from '@/lib/feedback';
import { C, F, categoryColor } from '@/lib/theme';
import { Pressy } from '@/components/Pressy';
import { Appear } from '@/components/Appear';

// Illustrations des catégories (maquette et images choisies par Tony) ; « Autres » garde un dessin.
const CATEGORY_IMAGES: Record<string, number> = {
  histoire: require('../../../assets/categories/histoire.png'),
  economie: require('../../../assets/categories/economie.png'),
  finance: require('../../../assets/categories/finance.png'),
  geopolitique: require('../../../assets/categories/geopolitique.png'),
  philosophie: require('../../../assets/categories/philosophie.png'),
  politique: require('../../../assets/categories/politique.png'),
  sciences: require('../../../assets/categories/sciences.png'),
  sante: require('../../../assets/categories/sante.png'),
  technologie: require('../../../assets/categories/technologie.png'),
  culture: require('../../../assets/categories/culture.png'),
  societe: require('../../../assets/categories/societe.png'),
  sport: require('../../../assets/categories/sport.png'),
};

const CATEGORY_FONT_SIZE = 58;
const ART_INSET = 10;

export default function SearchScreen() {
  useScreenName('recherche');
  const { call } = useApi();
  const { categories, categoryLabel } = useCatalog();
  const [q, setQ] = useState('');
  const [category, setCategory] = useState<string | null>(null);
  const [results, setResults] = useState<Card[] | null>(null);
  const [canGenerate, setCanGenerate] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { width: screenW } = useWindowDimensions();
  const cardW = (screenW - 32 - 12) / 2;
  // Taille unique et grande : un nom de 9 lettres (Politique) tient en entier ; les plus longs sont coupés au bord droit.
  const nameSize = Math.min(CATEGORY_FONT_SIZE, Math.floor((cardW - 24) / (0.52 * 9)));
  const artSize = Math.round(cardW * 0.5);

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
            <Pressy
              onPress={() => {
                setQ('');
                setCategory(null);
              }}
              accessibilityLabel="Effacer"
              hitSlop={10}>
              <Close size={18} color={C.muted} />
            </Pressy>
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
          // Nombre impair de catégories : une case vide garde la dernière carte à demi-largeur.
          data={categories.length % 2 ? [...categories, { id: '__vide', episodes: 0 }] : categories}
          key="cats"
          numColumns={2}
          keyExtractor={(c) => c.id}
          ListHeaderComponent={<SectionLabel style={{ marginTop: 18 }}>Catégories</SectionLabel>}
          contentContainerStyle={{ paddingHorizontal: 16, paddingBottom: 24 }}
          columnWrapperStyle={{ gap: 12 }}
          ItemSeparatorComponent={() => <View style={{ height: 12 }} />}
          renderItem={({ item, index }) => {
            if (item.id === '__vide') return <View style={{ flex: 1 }} />;
            const name = item.label ?? item.name ?? item.id;
            // Même disposition pour toutes les cartes : illustration dans un même cadre carré en haut à droite,
            // nom en entier et en grand en bas à gauche, la fin des noms longs coupée au bord droit.
            const big = item.short ?? name;
            const size = nameSize;
            const img = CATEGORY_IMAGES[item.id];
            return (
              <Appear index={index} style={{ flex: 1 }}>
              <Pressy
                onPress={() => setCategory(item.id)}
                haptic="select"
                scaleTo={0.96}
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
                  opacity: pressed ? 0.8 : 1,
                })}>
                {img ? (
                  <Image
                    source={img}
                    resizeMode="contain"
                    accessibilityIgnoresInvertColors
                    style={{ position: 'absolute', right: ART_INSET, top: ART_INSET, width: artSize, height: artSize, opacity: 0.55 }}
                  />
                ) : (
                  <View style={{ position: 'absolute', right: ART_INSET, top: ART_INSET, width: artSize, height: artSize, opacity: 0.55 }}>
                    <CategoryArt id={item.id} color={categoryColor(item.id)} />
                  </View>
                )}
                <Text size={12} weight="medium" color={C.muted} style={{ position: 'absolute', left: 14, top: 12 }}>
                  {item.episodes} épisode{item.episodes > 1 ? 's' : ''}
                </Text>
                <Text
                  weight="bold"
                  size={size}
                  color={categoryColor(item.id)}
                  style={{
                    position: 'absolute',
                    left: 12,
                    width: 4000,
                    bottom: 12,
                    lineHeight: size * 1.1,
                    letterSpacing: -0.05 * size,
                  }}>
                  {big}
                </Text>
              </Pressy>
              </Appear>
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
          renderItem={({ item, index }) => (
            <Appear index={index}>
              <EpisodeRow e={item} />
            </Appear>
          )}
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
