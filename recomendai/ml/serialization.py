"""Read trusted local experiment pickles, including pre-reorganization models."""

import pickle


class ModelUnpickler(pickle.Unpickler):
    def find_class(self, module, name):
        module = {
            "recomendai.ml_models": "recomendai.ml.models",
            "recomendai.cf": "recomendai.ml.item_item",
        }.get(module, module)
        return super().find_class(module, name)


def load_trained_model(stream):
    # Like pickle.load, this must never receive uploads or untrusted files.
    return ModelUnpickler(stream).load()
