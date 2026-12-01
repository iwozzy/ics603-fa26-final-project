import { View } from 'react-native';
import type { MovieSearchCandidate } from '../../../domain/movie-search';
import { MovieSearchRow } from './MovieSearchRow';
export function MovieSearchResults({ movies, resultSetKey }: { movies: readonly MovieSearchCandidate[]; resultSetKey: string }) {
  return <View>{movies.map((movie, position) => <View key={resultSetKey + ':' + position} testID={'movie-search-result-' + position}><MovieSearchRow movie={movie} /></View>)}</View>;
}
