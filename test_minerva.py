import unittest

import minerva_demo as m


class MinervaTests(unittest.TestCase):
    def test_p256_and_rfc6979_vector(self):
        private_key = int("C9AFA9D845BA75166B5C215767B1D6934E50C3DB36E89B127B8A622B120F6721", 16)
        nonce = int("A6E3C57DD01ABE90086538398355DD4C3B17AA873382B0F24D6129493D8A" "AD60", 16)
        expected_public = (
            int("60FED4BA255A9D31C961EB74C6356D68C049B8923B61FA6CE669622E60F29FB6", 16),
            int("7903FE1008B8BC99A41AE9E95628BC64F2F1B20C2D7E9F5177A3C294D4462299", 16),
        )
        expected_signature = (
            int("EFD48B2AACB6A8FD1140DD9CD45E81D69D2C877B56AAF991C34D0EA84EAF3716", 16),
            int("F7CB1C942D657C41D436C7A1B6E29F65F3E900DBB9AFF4064DC4AB2F843ACDA8", 16),
        )
        self.assertTrue(m.on_curve(m.G))
        self.assertIsNone(m.scalar_mult(m.N))
        self.assertEqual(m.scalar_mult(private_key), expected_public)
        self.assertEqual(m.sign(b"sample", private_key, nonce), expected_signature)
        self.assertTrue(m.verify(b"sample", expected_public, expected_signature))
        self.assertFalse(m.verify(b"changed", expected_public, expected_signature))
        self.assertFalse(m.verify(b"sample", expected_public, (expected_signature[0], expected_signature[1] - 1)))

    def test_hnp_identity_and_lattice_shape(self):
        private_key, _, samples, nonces = m.generate_samples(100, 7)
        for sample, nonce in zip(samples, nonces):
            t, u = m.hnp_values(sample)
            self.assertEqual((private_key * t - u) % m.N, nonce)
        lattice = m.build_lattice(m.bounded_hnp(samples, 20, True), True)
        self.assertEqual((lattice.nrows, lattice.ncols), (22, 22))
        self.assertTrue(all(isinstance(int(lattice[row, column]), int) for row in range(22) for column in range(22)))

        tied = [samples[0]._replace(timing=1), samples[1]._replace(timing=1)]
        expected = min((sample.timing, sample.z, *m.hnp_values(sample)) for sample in tied)
        self.assertEqual(m.bounded_hnp(tied, 1, False)[0][:2], expected[2:])

    def test_noise_model_and_bound_violations(self):
        private_key, _, samples, nonces = m.generate_samples(300, 7)
        self.assertIs(m.add_noise(samples, 0, 7), samples)
        noisy = m.add_noise(samples, 0.5, 7)
        self.assertEqual(noisy, m.add_noise(samples, 0.5, 7))
        self.assertEqual([s[:3] for s in noisy], [s[:3] for s in samples])
        self.assertNotEqual([s.timing for s in noisy], [s.timing for s in samples])
        # Geometric bounds are heuristic even without noise; heavy noise breaks many more of them.
        self.assertGreater(m.bound_violations(m.add_noise(samples, 3, 7), 60, private_key),
                           m.bound_violations(samples, 60, private_key) + 10)

    def test_seeded_private_key_recovery(self):
        private_key, public_key, samples, _ = m.generate_samples(1000, 44)
        result = m.recover_with_timeout(samples, public_key, 90, True, 20)
        self.assertTrue(result["verified"], result)
        self.assertEqual(int(result["key"], 16), private_key)


if __name__ == "__main__":
    unittest.main()
