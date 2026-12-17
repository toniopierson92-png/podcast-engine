// Bouton de bêta « Noter une remarque » : visible partout, il garde l'écran, l'épisode et la minute.
import { useState } from 'react';
import { KeyboardAvoidingView, Modal, Platform, Pressable, TextInput, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useApi } from '@/lib/api';
import { feel } from '@/lib/haptics';
import { useFeedbackScreen } from '@/lib/feedback';
import { usePlayer } from '@/lib/player';
import { C, F, formatDuration } from '@/lib/theme';

import { Note } from './icons';
import { PrimaryButton, Text } from './ui';

export function FeedbackButton() {
  const { call, connection } = useApi();
  const { screen } = useFeedbackScreen();
  const player = usePlayer();
  const insets = useSafeAreaInsets();
  const [open, setOpen] = useState(false);
  const [text, setText] = useState('');
  const [sending, setSending] = useState(false);
  const [done, setDone] = useState<string | null>(null);

  if (!connection) return null;

  // L'épisode en cours n'est joint que sur le lecteur, ou s'il est en train de jouer.
  const withEpisode = player.episode && (screen === 'lecteur' || player.playing);

  const send = async () => {
    if (!text.trim()) return;
    setSending(true);
    try {
      await call('/v1/feedback', {
        method: 'POST',
        body: {
          screen,
          text,
          episode_id: withEpisode ? player.episode!.id : null,
          position_s: withEpisode ? Math.round(player.position) : null,
        },
      });
      setText('');
      feel('success');
      setDone('Remarque enregistrée, merci !');
      setTimeout(() => {
        setDone(null);
        setOpen(false);
      }, 900);
    } catch (e) {
      setDone(e instanceof Error ? e.message : 'Envoi impossible.');
    } finally {
      setSending(false);
    }
  };

  return (
    <>
      <Pressable
        onPress={() => setOpen(true)}
        accessibilityRole="button"
        accessibilityLabel="Noter une remarque"
        style={({ pressed }) => ({
          // Languette discrète sur le bord droit, à mi-hauteur : elle ne cache aucun bouton.
          position: 'absolute',
          right: 0,
          top: '42%',
          width: 40,
          height: 48,
          borderTopLeftRadius: 16,
          borderBottomLeftRadius: 16,
          backgroundColor: 'rgba(31,31,31,0.92)',
          borderWidth: 1,
          borderRightWidth: 0,
          borderColor: C.line,
          alignItems: 'center',
          justifyContent: 'center',
          opacity: pressed ? 0.7 : 1,
        })}>
        <Note size={18} />
      </Pressable>
      <Modal visible={open} transparent animationType="slide" onRequestClose={() => setOpen(false)}>
        <KeyboardAvoidingView
          behavior={Platform.OS === 'ios' ? 'padding' : undefined}
          style={{ flex: 1, justifyContent: 'flex-end', backgroundColor: 'rgba(0,0,0,0.6)' }}>
          <Pressable style={{ flex: 1 }} onPress={() => setOpen(false)} accessibilityLabel="Fermer" />
          <View
            style={{
              backgroundColor: C.raised,
              borderTopLeftRadius: 28,
              borderTopRightRadius: 28,
              padding: 20,
              paddingBottom: insets.bottom + 20,
              gap: 14,
            }}>
            <Text weight="bold" size={24}>
              Noter une remarque
            </Text>
            <Text size={13} color={C.muted}>
              Écran : {screen}
              {withEpisode ? ` · « ${player.episode!.title} » à ${formatDuration(player.position)}` : ''}
            </Text>
            <TextInput
              value={text}
              onChangeText={setText}
              multiline
              autoFocus
              placeholder="Ce qui ne va pas, ce qui manque, une idée…"
              placeholderTextColor="#5E5E5E"
              style={{
                minHeight: 120,
                borderRadius: 18,
                borderWidth: 1,
                borderColor: C.line,
                backgroundColor: C.bg,
                color: C.text,
                padding: 14,
                fontFamily: F.regular,
                fontSize: 16,
                textAlignVertical: 'top',
              }}
            />
            {done ? <Text color={C.muted}>{done}</Text> : null}
            <PrimaryButton label="Enregistrer la remarque" onPress={send} loading={sending} disabled={!text.trim()} />
          </View>
        </KeyboardAvoidingView>
      </Modal>
    </>
  );
}
