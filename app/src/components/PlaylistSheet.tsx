// Feuille « Ajouter à une playlist » : coche les playlists où ranger l'épisode, ou en crée une.
import { useCallback, useEffect, useState } from 'react';
import { KeyboardAvoidingView, Modal, Platform, Pressable, ScrollView, TextInput, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useApi, type Playlist } from '@/lib/api';
import { feel } from '@/lib/haptics';
import { useToast } from '@/lib/toast';
import { C, F } from '@/lib/theme';

import { Check, Plus } from './icons';
import { ErrorLine, Text } from './ui';

export function PlaylistSheet({ episodeId, title, onClose }: { episodeId: string | null; title?: string; onClose: () => void }) {
  const { call } = useApi();
  const insets = useSafeAreaInsets();
  const toast = useToast();
  const [lists, setLists] = useState<Playlist[] | null>(null);
  const [name, setName] = useState('');
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    if (!episodeId) return;
    call<Playlist[]>(`/v1/playlists?episode_id=${episodeId}`)
      .then((l) => {
        setLists(l);
        setError(null);
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, [call, episodeId]);

  useEffect(() => {
    setLists(null);
    setName('');
    load();
  }, [load]);

  const toggle = async (p: Playlist) => {
    feel('select');
    toast(p.contains ? `Retiré de « ${p.name} »` : `Ajouté à « ${p.name} »`);
    setLists((l) => (l ?? []).map((x) => (x.id === p.id ? { ...x, contains: !p.contains, count: x.count + (p.contains ? -1 : 1) } : x)));
    try {
      await call(`/v1/playlists/${p.id}/episodes/${episodeId}`, { method: p.contains ? 'DELETE' : 'PUT' });
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      load();
    }
  };

  const create = async () => {
    const n = name.trim();
    if (!n) return;
    try {
      const p = await call<Playlist>('/v1/playlists', { method: 'POST', body: { name: n } });
      await call(`/v1/playlists/${p.id}/episodes/${episodeId}`, { method: 'PUT' });
      setName('');
      feel('success');
      toast(`Ajouté à « ${p.name} »`);
      load();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <Modal visible={!!episodeId} transparent animationType="slide" onRequestClose={onClose}>
      <KeyboardAvoidingView
        behavior={Platform.OS === 'ios' ? 'padding' : undefined}
        style={{ flex: 1, justifyContent: 'flex-end', backgroundColor: 'rgba(0,0,0,0.6)' }}>
        <Pressable style={{ flex: 1 }} onPress={onClose} accessibilityLabel="Fermer" />
        <View
          style={{
            maxHeight: '80%',
            backgroundColor: C.raised,
            borderTopLeftRadius: 28,
            borderTopRightRadius: 28,
            padding: 20,
            paddingBottom: insets.bottom + 20,
            gap: 14,
          }}>
          <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
            <Text weight="bold" size={24}>
              Ajouter à une playlist
            </Text>
            <Pressable onPress={onClose} accessibilityRole="button" hitSlop={10}>
              <Text color={C.muted}>OK</Text>
            </Pressable>
          </View>
          {title ? (
            <Text size={13} color={C.muted} numberOfLines={1}>
              {title}
            </Text>
          ) : null}
          {error ? <ErrorLine message={error} onRetry={load} /> : null}
          <ScrollView contentContainerStyle={{ gap: 4 }} keyboardShouldPersistTaps="handled">
            {(lists ?? []).map((p) => (
              <Pressable
                key={p.id}
                onPress={() => toggle(p)}
                accessibilityRole="checkbox"
                accessibilityState={{ checked: p.contains }}
                style={({ pressed }) => ({
                  flexDirection: 'row',
                  alignItems: 'center',
                  gap: 14,
                  paddingVertical: 12,
                  opacity: pressed ? 0.7 : 1,
                })}>
                <View
                  style={{
                    width: 26,
                    height: 26,
                    borderRadius: 13,
                    borderWidth: p.contains ? 0 : 1.5,
                    borderColor: C.muted,
                    backgroundColor: p.contains ? C.text : 'transparent',
                    alignItems: 'center',
                    justifyContent: 'center',
                  }}>
                  {p.contains ? <Check /> : null}
                </View>
                <Text size={16} weight="medium" style={{ flex: 1 }} numberOfLines={1}>
                  {p.name}
                </Text>
                <Text size={13} color={C.muted}>
                  {p.count}
                </Text>
              </Pressable>
            ))}
            {lists && lists.length === 0 ? (
              <Text color={C.muted} style={{ paddingVertical: 8 }}>
                Tu n'as pas encore de playlist. Crée la première ci-dessous.
              </Text>
            ) : null}
          </ScrollView>
          <View
            style={{
              flexDirection: 'row',
              alignItems: 'center',
              gap: 10,
              height: 52,
              borderRadius: 26,
              borderWidth: 1,
              borderColor: C.line,
              backgroundColor: C.bg,
              paddingLeft: 18,
              paddingRight: 6,
            }}>
            <TextInput
              value={name}
              onChangeText={setName}
              placeholder="Nouvelle playlist"
              placeholderTextColor="#5E5E5E"
              maxLength={60}
              returnKeyType="done"
              onSubmitEditing={create}
              accessibilityLabel="Nom de la nouvelle playlist"
              style={{ flex: 1, color: C.text, fontFamily: F.regular, fontSize: 16 }}
            />
            <Pressable
              onPress={create}
              disabled={!name.trim()}
              accessibilityRole="button"
              accessibilityLabel="Créer la playlist"
              style={{
                width: 40,
                height: 40,
                borderRadius: 20,
                backgroundColor: C.text,
                alignItems: 'center',
                justifyContent: 'center',
                opacity: name.trim() ? 1 : 0.35,
              }}>
              <Plus size={18} />
            </Pressable>
          </View>
        </View>
      </KeyboardAvoidingView>
    </Modal>
  );
}
