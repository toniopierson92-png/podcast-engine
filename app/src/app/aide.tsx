// Questions fréquentes : jetons, formules, création, confidentialité.
import { router } from 'expo-router';
import { ScrollView, View } from 'react-native';

import { ChevronDown } from '@/components/icons';
import { IconButton, Screen, Text } from '@/components/ui';
import { useScreenName } from '@/lib/feedback';
import { C } from '@/lib/theme';

const FAQ: [string, string][] = [
  ['Comment marchent les jetons ?', '1 jeton = 5 minutes de podcast. Un épisode de 10 minutes coûte 2 jetons, le double avec une voix premium. Changer les voix d’un épisode existant coûte moitié moins.'],
  ['Mes jetons du mois se cumulent-ils ?', 'Non : les jetons de ta formule repartent à zéro chaque mois, et ils sont utilisés en premier. Les jetons offerts ou achetés, eux, ne périment pas.'],
  ['Et si la création échoue ?', 'Les jetons réservés te sont rendus automatiquement.'],
  ['Pourquoi l’appli me propose un épisode qui existe déjà ?', 'Si quelqu’un a déjà traité ton sujet, tu peux l’écouter gratuitement. Tu peux quand même créer ta propre version.'],
  ['Qui voit mes épisodes ?', 'Ils sont publics par défaut et apparaissent dans le feed. Coche « Garder privé » à la création, ou change-le depuis le lecteur.'],
  ['Les informations sont-elles fiables ?', 'Chaque épisode s’appuie sur des recherches dont les sources sont listées dans le lecteur, puis le texte est vérifié. Une IA peut quand même se tromper : vérifie ce qui compte pour toi.'],
  ['Puis-je imiter la voix de quelqu’un ?', 'Non. Seules les voix du catalogue sont disponibles.'],
];

export default function HelpScreen() {
  useScreenName('aide');
  return (
    <Screen>
      <View style={{ paddingHorizontal: 16, paddingTop: 4 }}>
        <IconButton label="Retour" onPress={() => router.back()} style={{ transform: [{ rotate: '90deg' }] }}>
          <ChevronDown />
        </IconButton>
      </View>
      <ScrollView contentContainerStyle={{ padding: 16, paddingBottom: 40, gap: 22 }}>
        <Text weight="bold" size={34} style={{ lineHeight: 38 }}>
          Questions fréquentes
        </Text>
        {FAQ.map(([q, a]) => (
          <View key={q} style={{ gap: 6 }}>
            <Text weight="semibold" size={17}>
              {q}
            </Text>
            <Text size={15} color={C.muted} style={{ lineHeight: 22 }}>
              {a}
            </Text>
          </View>
        ))}
      </ScrollView>
    </Screen>
  );
}
